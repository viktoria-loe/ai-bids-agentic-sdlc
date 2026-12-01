# ai-bids-agentic-sdlc

A product built end to end by the agentic SDLC factory: agents build it from planned tickets, and people plan the work, decide the exceptions and tend the factory. The product is not chosen yet; its brief will land in [docs/plans/](docs/plans/).

- How agents and people work here: [AGENTS.md](AGENTS.md)
- [How a ticket moves through the factory, and what each label means](docs/factory/README.md)
- Architecture and decisions: [docs/architecture/](docs/architecture/)

Work arrives as GitHub issues, one ticket per issue. A ticket's stage is its `status:` label. The [Project board](https://github.com/users/viktoria-loe/projects/2) only displays the issues.

The factory itself is developed in [viktoria-loe/Agentic-SDLC](https://github.com/viktoria-loe/Agentic-SDLC); this repository's factory files are a copy of it.
