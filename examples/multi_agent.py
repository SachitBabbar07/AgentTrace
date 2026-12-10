"""Run concurrent catalog and shipping agents against read-only local data."""

import argparse
import asyncio
from dataclasses import asdict, dataclass

from agenttrace import AgentTrace

from ._common import ChatProvider, configure_cli, open_example, print_result

_CATALOG = {"AT-200": ("Dock 200", True), "AT-300": ("Dock 300", False)}
_SHIPPING = {"US": "five business days", "GB": "seven business days", "DE": "three business days"}


@dataclass(frozen=True, slots=True)
class CatalogResult:
    name: str
    available: bool


async def catalog_agent(client: AgentTrace, sku: str) -> CatalogResult:
    async with client.span("catalog.agent", kind="agent") as component:
        async with component.span("catalog.lookup", kind="tool", input={"sku": sku}) as lookup:
            name, available = await asyncio.to_thread(_CATALOG.__getitem__, sku)
            result = CatalogResult(name, available)
            lookup.set_output(asdict(result))
            return result


async def policy_agent(client: AgentTrace, country: str) -> str:
    async with client.span("policy.agent", kind="agent") as component:
        async with component.span(
            "policy.lookup", kind="tool", input={"country": country}
        ) as lookup:
            delivery_time = await asyncio.to_thread(_SHIPPING.__getitem__, country)
            lookup.set_output(delivery_time)
            return delivery_time


async def run(
    client: AgentTrace,
    sku: str,
    country: str,
    provider: ChatProvider | None = None,
) -> tuple[str, str]:
    async with client.start_trace(
        "fulfillment.coordinator",
        tags=("example", "multi-agent"),
        input={"sku": sku, "country": country},
    ) as trace:
        catalog, delivery = await asyncio.gather(
            catalog_agent(client, sku), policy_agent(client, country), return_exceptions=True
        )
        if isinstance(catalog, BaseException) or isinstance(delivery, BaseException):
            error = catalog if isinstance(catalog, BaseException) else delivery
            assert isinstance(error, BaseException)
            if not isinstance(error, KeyError):
                raise error
            trace.record_error(error)
            return trace.trace_id, "No fulfillment estimate was available for that SKU or country."
        availability = "available" if catalog.available else "out of stock"
        facts = f"{catalog.name} is {availability}. Shipping to {country} takes {delivery} from dispatch."
        answer = facts
        if provider:
            async with trace.span("fulfillment.generate", kind="llm") as generation:
                answer = await asyncio.to_thread(
                    provider.ask,
                    generation,
                    system="Write a concise fulfillment update using all supplied facts.",
                    prompt=facts,
                )
        async with trace.span("fulfillment.evaluate", kind="evaluation") as evaluation:
            required = (catalog.name, availability, country, delivery)
            matched = [fact for fact in required if fact.casefold() in answer.casefold()]
            evaluation.set_metadata(
                {
                    "score": len(matched) / len(required),
                    "method": "literal fact coverage",
                    "matched": len(matched),
                }
            )
        trace.set_output(answer)
    return trace.trace_id, answer


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    configure_cli(parser)
    parser.add_argument("--sku", default="AT-200")
    parser.add_argument("--country", default="US")
    args = parser.parse_args()
    with open_example(args) as (client, provider):
        print_result(*asyncio.run(run(client, args.sku, args.country, provider)))


if __name__ == "__main__":
    main()
