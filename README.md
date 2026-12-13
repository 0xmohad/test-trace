# TestTrace

TestTrace is an experimental GenLayer Intelligent Contract that compares written test descriptions with software scenarios. It builds a scenario-by-test matrix, identifies potential coverage gaps, and tracks changes between versions. It does not execute tests, inspect source code, or establish that software works correctly.

## How it works

1. A submitter provides 1 to 4 scenarios and 1 to 4 test descriptions. Each item has a stable ID and text. The new record starts as `PENDING`.
2. The submitter requests an assessment. The leader uses an LLM to classify every scenario and test pair as `COVERED`, `NOT_COVERED`, or `UNCLEAR`. A `COVERED` cell must include an exact quote from that test description.
3. Each validator independently repeats the assessment. A validator checks that the leader's matrix is complete, correctly ordered, and structurally valid, then compares every label with its own. The quote must occur in the relevant test description, but the validator's quote need not match the leader's quote.
4. After the nondeterministic block returns, deterministic code derives a result for each scenario. At least one `COVERED` cell gives `COVERED`. Otherwise, at least one `UNCLEAR` cell gives `REVIEW`; if all cells are `NOT_COVERED`, the result is `GAP`. The record becomes `ASSESSED`.
5. The submitter can create a linked revision after assessment. Once the revision is assessed, its `changes` list compares the scenario IDs, text, and statuses with its parent. Records remain readable, and each chain supports up to three revisions.

The leader and validators must agree on every pair's label. A malformed or ungrounded leader response is rejected. Validators can disagree even when answers are reasonable, especially with larger matrices, and an assessment may fail to reach consensus. Agreement is not proof that a classification is correct.

## Interface

- `submit(scenarios_json, tests_json)`: Create a record and return its ID. Both arguments are JSON arrays encoded as strings.
- `assess(record_id)`: Assess a pending record. Only its submitter can call this method.
- `revise(record_id, scenarios_json, tests_json)`: Create a linked revision of an assessed record. Only its submitter can call this method. At least one input must change, and each record can have one child.
- `get_record(record_id)`: Return a JSON string containing inputs, status, matrix, scenario results, links, and changes.
- `get_count()`: Return the number of records.

Each array contains 1 to 4 objects with exactly `id` and `text` keys. IDs must be unique within their array, 1 to 32 characters long, and use only ASCII letters, digits, underscores, or hyphens. Text must contain 8 to 800 characters after trimming. Each JSON argument is limited to 6,000 characters.

Use the same scenario ID across revisions when tracking the same scenario. `scenario_change` describes the scenario text: `UNCHANGED`, `TEXT_CHANGED`, `ADDED`, or `REMOVED`. An unchanged scenario can still have a different result when tests or model judgments change. Status differences are observations, not proof of why a change occurred.

## Example input

For `scenarios_json`:

```json
[{"id":"login","text":"A valid user can log in successfully."},{"id":"lock","text":"After five failed login attempts, the account is locked."}]
```

For `tests_json`:

```json
[{"id":"test_login","text":"Verify that a valid user can log in successfully."}]
```

The contract compares descriptions only. A `COVERED` result means that the model and consensus accepted the description as covering the scenario, not that the test exists, was executed, or passed.

## Studio evidence

The experimental contract was deployed on GenLayer Studio at [`0x5B286cC9263c73952b03cB2f7e1576c507E66F07`](https://explorer-studio.genlayer.com/address/0x5B286cC9263c73952b03cB2f7e1576c507E66F07). The [deployment transaction](https://explorer-studio.genlayer.com/tx/0x3ce4c991559f81250aadbac108a29e46176470273dc16248313f9d1b9edbc8c1) was finalized with an accepted consensus result and successful constructor execution.

For the example above, the [first assessment](https://explorer-studio.genlayer.com/tx/0x00ca8fa784e57b2e14a8dd933c3cc4779e89ca070eef42bcb82be614e4ca3690) was finalized and accepted. It classified the login pair as `COVERED` and the lock pair as `NOT_COVERED`; the scenario results were `COVERED` and `GAP`.

A [revision](https://explorer-studio.genlayer.com/tx/0x8a410ed9670ec180840340ccc92d7a70209ad098381f5fa0b8bcbd6f456ce18a) added a description for the lock test. The [revised assessment](https://explorer-studio.genlayer.com/tx/0xc25f168c43bee8f058efb5673f944958e8755673c3c32f71f593ee24ea2bdbfc) was finalized and accepted. Both scenarios were `COVERED`, and the stored change for `lock` was `GAP` to `COVERED`. These two assessments are examples, not evidence of general accuracy or security.

## Local checks

The following checks passed locally with Python 3.13.18, `genvm-linter` 0.11.0, `genlayer-test` 0.29.2, and an SDK v0.2.16 bundle:

```sh
python -m pip install genvm-linter==0.11.0 genlayer-test==0.29.2 pytest
python -m py_compile contracts/test_trace.py tests/test_direct.py
genvm-lint check contracts/test_trace.py
genvm-lint typecheck contracts/test_trace.py
python -m pytest -q tests/test_direct.py
```

The test suite has 38 passing Direct Mode cases, including input validation, full matrix checks, quote validation, owner access, revisions, status aggregation, and simulated validator agreement and disagreement. LLM responses are mocked. These local tests do not run real LLMs or network consensus. This environment used a cached SDK bundle after an SDK download failed; a fresh environment may need a working download or a compatible cache.

## Limitations and safety

- Inputs and stored results may be public and durable. Do not submit secrets, personal information, or confidential test descriptions. Model processing may involve external services depending on the network.
- A quote proves only that the text appears in a supplied test description. It does not prove semantic relevance, implementation, execution, or correctness.
- Models can make mistakes or be influenced by adversarial input. Prompt instructions are not a security boundary. Human review is needed for all classifications.
- The submitter controls the descriptions. Results are not an independent certification of a project's testing or security.
- There is no deletion, expiry, dispute resolution, or anti-spam mechanism. No independent security audit has been performed. This experiment is not production-ready.
