# Demo video script

**Target runtime** 2 minutes 40 seconds

Open the live workspace ahead of the recording and let it finish any cold start. Use the public synthetic workspace and keep the browser at a desktop viewport so the waterfall and span inspector fit side by side. [Live workspace](https://agenttrace-dj33.onrender.com/)

| Time | On screen | Narration |
| --- | --- | --- |
| 0:00–0:20 | Open **Overview** and show the synthetic demo label. | “An AI assistant timed out. Was the delay in retrieval, a tool, or generation? AgentTrace ties each step to the same request. This public workspace uses synthetic records, so anyone can follow the walkthrough.” |
| 0:20–0:55 | Open **Traces**, filter **Status** to **Error**, and open a failed trace. Point to **Vector search** under **Retrieve knowledge**, then select **Generate answer** and its error tab. | “Here is the failed request. Retrieval completed, and we can see the vector search it ran. Generation is the failing step. Its span recorded a provider timeout and says generation exceeded its deadline.” |
| 0:55–1:40 | Open **Evaluations**. Select **Groundedness**, enter the sample below into **Output** and **Reference context**, then select **Run preview**. Show the three claim rows and their excerpts. | “Now I’ll check a sample answer against the evidence I have. The closing time is supported. The twelve-month warranty is contradicted by the twenty-four-month policy. The Saturday claim is unverified because these excerpts say nothing about weekend hours.” |
| 1:40–2:10 | Open **Experiments**. Select **Support policy · extractive** and set **Compare score** to **Support policy · keyword-brief**. Show the comparable-example summary. | “A single trace helps diagnose the issue. A versioned dataset helps test whether a change fixes it. These saved runs use the same support-policy examples, so I can see which cases improve or regress.” |
| 2:10–2:40 | Return to the trace inspector. End with the demo and GitHub links on screen. | “The Python SDK and OpenTelemetry ingestion feed a FastAPI service, with a React workspace and PostgreSQL in the hosted deploy. On the held-out synthetic benchmark, the revised evaluator matched twenty-two of twenty-eight labels, up from sixteen. You can try the public demo from the link below.” |

## Evaluation sample

Paste into **Output**.

```text
The support desk closes at 5 PM. The warranty lasts 12 months. The support desk opens on Saturdays.
```

Paste into **Reference context**, with one excerpt per line.

```text
The support desk closes at 5 PM.
The warranty lasts 24 months.
```

The preview returns one supported, one contradicted and one unverified claim, with a score of 33.3%.

## Video description

Tour AgentTrace, a self-hosted workspace for tracing and evaluating AI applications. Follow a failed request in the span waterfall, preview an evidence-based answer check, and compare saved experiment variants. [Live demo](https://agenttrace-dj33.onrender.com/) · [Source repository](https://github.com/SachitBabbar07/AgentTrace) · [Benchmark methodology](https://github.com/SachitBabbar07/AgentTrace/blob/main/benchmarks/RESULTS.md)

[Five-minute demo walkthrough](../docs/DEMO.md)
