# Development Workflow

This document describes how the technical team will coordinate implementation of the Arke Delivery Telegram Bot.

## 1. GitHub Issues for task management

Each task should be tracked in a GitHub Issue. An issue should include:

- A clear title describing the task.
- Context or the problem being addressed.
- Expected outcome or acceptance criteria.
- Relevant dependencies or links.
- An assignee, when the task is ready to be assigned.

Issues should be small enough to implement and review within a reasonable period. If an issue contains several independent tasks, split it into smaller issues.

## 2. Development process

1. Review the project documentation and assigned issue.
2. Ask for clarification before implementation if requirements or acceptance criteria are unclear.
3. Create a feature branch from the current main branch.
4. Implement the assigned change and add or update tests where appropriate.
5. Open a pull request referencing the issue (for example, `Closes #12`).
6. Request review and address feedback.
7. Merge only after the required review and checks have passed.

Do not commit directly to the main branch for feature work.

## 3. Issue and pull request updates

- Keep the issue updated when work begins, becomes blocked, or is completed.
- Explain blockers in the issue and identify what clarification or support is needed.
- Keep pull requests focused on the issue they address.
- Include a short summary, testing performed, and any relevant screenshots or logs in the pull request description.

## 4. Definition of done

A task is complete when:

- Its acceptance criteria are met.
- Relevant tests pass.
- The change has been reviewed and approved.
- Documentation is updated where necessary.
- The pull request is merged according to repository rules.

## 5. Team communication

Use GitHub Issues and pull request discussions for technical decisions that should remain attached to the work. Use the team's agreed communication channel for coordination, questions, and urgent blockers.
