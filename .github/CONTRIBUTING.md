# Contributing to Space Works

Thanks for contributing! The full guide is **[docs/project/contributing.md](../docs/project/contributing.md)**:
setup, tests, code conventions, recipes for common changes, and how a pull request gets merged.

The short version:

1. Set up with [DEVELOPMENT.md](DEVELOPMENT.md): `./scripts/dev.sh up --build`.
2. Branch from the latest `dev` (`feature/<slug>` or `fix/<slug>`). Never work on `dev` or `main` directly.
3. Keep the change to one concern, with its tests and docs. Run `./scripts/dev.sh affected`.
4. Open the pull request against **`dev`**. Say what changed and why, and name any new environment variables,
   migrations or manual steps. The Tests workflow runs the backend and frontend suites on it.
5. Only the maintainer, [Shaan Shoukath](https://github.com/Shaan-Shoukath), merges into `main`. Every merge
   there publishes a release.

## Reporting issues

Open a GitHub issue with what you expected, what happened, the steps to reproduce it and your environment. Report
security problems privately, as the [security policy](SECURITY.md) describes.

## Licensing

Space Works is licensed under the [GNU Affero General Public License v3](../LICENSE) (AGPL-3.0-or-later).
**No CLA is required.** By submitting a pull request you agree that your contribution is offered under the same
licence. You keep the copyright, and merged contributors are credited in [CONTRIBUTORS.md](CONTRIBUTORS.md).
