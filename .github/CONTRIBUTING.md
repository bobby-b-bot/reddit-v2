# Contributing

Thanks for helping! Everyone taking part follows the [Code of Conduct](CODE_OF_CONDUCT.md).

## Report a bug or suggest an idea

Open an issue with the **Bug report** or **Feature request** form. For a bug, the most useful details are what you did, what the bot did instead, the version you run, and the relevant lines from `docker compose logs bot`. **Remove credentials and passwords from logs before posting them.**

Found a security problem? Don't open an issue: see the [security policy](SECURITY.md).

## Change the code

1. Fork the repo and create a branch.
2. Set it up and check your change as described in the README (**Local Development**): create a virtual environment, `pip install -e ".[dev]"`, then

   ```bash
   ruff check .      # lint
   pytest            # tests; the README shows how to run the database ones too
   ```

3. Keep pull requests small and about one thing, with tests for new behaviour. A new setting goes in the README, `.env.example` and `docker-compose.yml`.
4. Open a pull request and fill in its checklist. GitHub Actions runs the lint and tests on it.
