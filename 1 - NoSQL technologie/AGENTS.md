# Project instructions

## Project overview

This repository contains an individual university semester
project for a NoSQL databases course.

The complete assignment is available in assignment/zadani.html.
Read the assignment before making implementation decisions.

The project consists of two independent parts.

1. MongoDB – production process monitoring and quality
   analysis of precast concrete elements.
2. Elastic Stack – energy consumption and weather analysis.

## General rules

- Preserve the original repository structure.
- Follow the assignment requirements strictly.
- Work only on the currently requested implementation stage.
- Do not implement future stages without explicit instructions.
- Prefer simple, understandable and maintainable solutions.
- Avoid unnecessary dependencies and abstractions.
- Explain important architectural and configuration decisions.
- Report any conflicts between instructions and the assignment.
- Do not invent test results, measurements or data sources.
- Do not commit or push changes unless explicitly requested.

## Docker requirements

- Use Docker Compose Specification without the version attribute.
- All services must use explicitly pinned image versions.
- Never use the latest tag.
- Use environment variables for configurable values.
- Keep .env excluded from Git.
- Maintain .env.example with working example values.
- Use healthchecks and dependency conditions.
- Do not use fixed sleep delays for service readiness.
- All initialization scripts must be idempotent.
- The complete solution must start using docker compose up -d.
- No manual initialization is allowed.
- Ensure compatibility with x86_64 and 16 GB of RAM.
- Do not remove persistent volumes without explicit approval.

## MongoDB requirements

- Use the official MongoDB Docker image.
- Deploy a sharded MongoDB cluster.
- Configure three shards.
- Each shard must consist of a three-member replica set.
- Configure a three-member config server replica set.
- Configure at least one mongos router.
- Generate the authentication keyfile automatically
  during initialization.
- Never store the generated keyfile in Git.
- Implement authentication and role-based authorization.
- Define JSON Schema validation for every application collection.
- Ensure actual data distribution across all three shards.
- Verify data distribution using $shardedDataDistribution.
- Configure persistent storage for all database nodes.
- Explicitly configure memory consumption.
- Provide a container-based cluster verification script.
- Use MongoDB Compass Web if compatible with the selected setup.

## Documentation

- Write documentation in Czech.
- Write source code, identifiers and code comments in English.
- Maintain README.md and HOWTO.md incrementally.
- Document configuration decisions and their reasoning.
- Keep track of AI-assisted work and actual corrections.
- Record all external sources used.

## Testing

- Test every implemented feature when possible.
- Verify that repeated initialization does not duplicate data.
- Distinguish between implemented and successfully tested features.
- Report commands and actual test results.

## After completing each task

Provide a summary containing:

1. Changes made.
2. Files created or modified.
3. Explanation of the implementation.
4. Tests performed and their results.
5. Remaining issues and risks.
6. Suggested Git commit message.