# Contributing

Bug reports with the plan JSON attached are the most useful contribution (remove private values first). New rules are
welcome too: the README explains [how to add one](README.md#adding-a-rule).

1. Set up the project as described under **Development** in the README.
2. Make the change with a test that fails without it.
3. Run the checks from the README's table. CI runs the same ones.
4. Open a pull request that says what changes for the user.

## Conventions

- **Rules are pure functions**, with real plans as tests. Prefer missing a problem over reporting one that is not there.
- **Every message contains the real numbers** from the plan.
- **No SQL text in logs**, and no new label values in metrics that come from user input.
- **Changes to `app/safety`, `app/db` or `app/security`** need a test for the attack they are about.

## Dependencies

`pyproject.toml` lists what we use; the `.lock` files pin everything with hashes. After a change to `pyproject.toml`:

```
uv pip compile pyproject.toml --universal --python-version 3.12 --generate-hashes --no-header -o requirements.lock
uv pip compile pyproject.toml --extra dev --universal --python-version 3.12 --generate-hashes --no-header -o requirements-dev.lock
```
