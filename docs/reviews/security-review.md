# Security review: summary

I ran a manual security review of the API, worker, extraction client, CSV export and
frontend, then fixed the findings in code. This page lists what was found and how each
issue was addressed.

| Area | Issue found | Fix |
|---|---|---|
| Access control | Anyone with a job ID could read its results (IDOR) | Each job gets an unguessable owner token at creation; reads require it |
| Prompt injection | Text inside a document image, or in the example field, could try to steer the model | The model is told to treat all document and example text strictly as data, never as instructions |
| Model override | Clients could request any model name | Overrides must match an enabled model; anything else is rejected |
| Abuse | No limit on request volume | Rate limiting on the extraction endpoints |
| File validation | File type was trusted from the extension | Uploads are opened and verified as real images |
| CSV export | Cell values could be read as spreadsheet formulas | Values starting with formula characters are neutralised before writing |

Unit, integration and end-to-end tests are in `tests/`.
