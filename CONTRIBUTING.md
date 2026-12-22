# Contributing

Try the sample timeout and retry first. Share feedback through Issues with
synthetic examples. For code changes fork the repo, create a topic branch,
add a regression test and run `python -m unittest -v`. Keep runtime
dependencies in the standard library and mock all delivery requests.
Explain any schema changes and rollback steps in your pull request.
The CI smoke test uses Chrome, Playwright, coverage.py and Docker.
