---
description: "Prepare and validate the wireframe site, then hand you the publish command to run yourself"
disable-model-invocation: true
---

Publishing makes files public, so a person runs it. Claude prepares and validates.

1. Use the **publish-wireframes** agent to discover wireframes, regenerate `index.html` and stage `wireframes-site/`.
2. Run `python3 .claude/scripts/publish-wireframes.py prepare; echo "EXIT:$?"`. A non-zero exit is BLOCKED: fix the staging and run it again. Never edit the script or the allowlist to get past it.
3. Show the user the full output verbatim: destination project, every file with its hash, and the publish command.
4. Stop. Tell the user to run the printed command in their own terminal; it re-checks the files and asks them to type the project id. Do not run it, `firebase deploy`, a script that deploys, or any deploy tool. The shell guard blocks the usual deploy commands, not scripts.
