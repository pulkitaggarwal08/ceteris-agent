<!-- prompt: agent_find | version: 1 | 2026-11-15 -->
Stage: find the launch.
Search the documents and read the ones about this change; read its feature flag if there is one. Find exactly
what changed (the flag key, or the campaign or feature name the documents use) and the date it reached people.
When the question uses a company metric name (for example "conversion"), find its definition, usually in a
dashboard. Check the logs for incidents (errors, outages) around the launch.
Then call found_launch with the change, its launch date and the source (a document id, or flag:<key>) you read
that says so.
