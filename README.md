# Verified AI Code Generation: Prompt and Pipeline Language (Track 6)

The LLM proposes a typed LLM-workflow program; our language verifies it before anything runs.

```
request -> Gemini (Vertex AI) -> lexer/parser -> Canonical AST (Pydantic)
        -> semantic analyzer -> Graphviz DAG / executor
        ^---- structured diagnostics (phase, error_code, message, hint), max 3 retries ----'
```

## Setup
```
pip install -r requirements.txt
export GOOGLE_CLOUD_PROJECT=<your project>   # for live Gemini calls
export PPL_MODEL=<current Flash model ID from the Vertex AI docs>
```

## Dec 2 demo commands (no network needed except `gen` / `--live`)
```
python -m plpl parse examples/valid_1_support.pl        # AST (do this for 3 diverse inputs)
python -m plpl parse examples/syntax_error.pl           # clean syntax error with position
python -m plpl run   examples/valid_1_support.pl --negative   # accepted, DAG, executed
python -m plpl check examples/invalid_type_mismatch.pl  # rejected with diagnostic + hint
python -m plpl offline-demo                             # scripted Gemini: wrong -> repaired
python -m plpl gen "Summarize the doc and escalate if negative" --condition a --repair   # live
python -m plpl gen "..." --condition b                  # schema-constrained JSON (live)
```
`out/workflow.dot` (and `.png` if Graphviz `dot` is installed) holds the compiled flowchart. Run `python -m pytest tests` for the tests.

## Layout
- `GRAMMAR.ebnf` formal grammar; `plpl/parser.py` hand-written lexer and recursive-descent parser
- `plpl/ast_nodes.py` Canonical AST (Pydantic); `plpl/catalog.pl` available types and steps
- `plpl/analyzer.py` semantic checks E001-E006; `plpl/pipeline.py` Conditions a/b and repair loop (c)
- `plpl/llm.py` google-genai client, disk cache, token log (`logs/tokens.jsonl`); `plpl/interp.py` executor; `plpl/graph.py` DOT output

## Design decisions
- Steps are declared like typed functions; the analyzer checks that each step's output type matches the next step's input type.
- Branch predicates are validated against real fields and allowed enum values.
- Condition b uses a flat, non-recursive JSON schema (each statement has an optional guard), which is converted into the same Canonical AST.
- Responses are cached by prompt + model + schema hash; temperature 0.1; Flash-tier model.

## AI-Tool Usage Disclosure
Claude (Anthropic) was used to draft the initial grammar, parser, analyzer, pipeline code, and this README. [Add: what you reviewed, changed, tested yourselves, and which parts each partner wrote.]
