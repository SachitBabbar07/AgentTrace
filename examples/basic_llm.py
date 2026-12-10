"""Send one real request to an explicitly configured OpenAI-compatible endpoint."""

import argparse

from agenttrace import AgentTrace

from ._common import ChatProvider, configure_cli, open_example, print_result


def run(client: AgentTrace, provider: ChatProvider, prompt: str) -> tuple[str, str]:
    with client.start_trace("basic_llm.answer", tags=("example",), input=prompt) as trace:
        with trace.span("chat.completion", kind="llm") as generation:
            answer = provider.ask(
                generation, system="Answer the question concisely.", prompt=prompt
            )
        trace.set_output(answer)
    return trace.trace_id, answer


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    configure_cli(parser, model_required=True)
    parser.add_argument(
        "--prompt", default="Why does a distributed trace need parent and child spans?"
    )
    args = parser.parse_args()
    with open_example(args) as (client, provider):
        if provider is None:
            raise SystemExit("Supply --model to run the basic LLM example.")
        print_result(*run(client, provider, args.prompt))


if __name__ == "__main__":
    main()
