import json

from google import genai
from google.genai import types
from pydantic import BaseModel

from app.config import Config

_client = genai.Client(api_key=Config.GEMINI_API_KEY)

EXTRACTION_PROMPT = (
    "Extract structured data from this document image (invoice or order slip). "
    "Fill every field you can find; leave a field null if it is genuinely absent "
    "from the document rather than guessing a value."
)

TABLE_EXTRACTION_PROMPT = (
    "Extract the given fields from this document as a flat table, one row per "
    "line-item entry (e.g. one row per payment, per product, per transaction — "
    "whatever repeats in the document). Some of the given fields may describe "
    "the document as a whole rather than a specific line item (e.g. a vehicle "
    "number, a customer name, a from/to route, a document date) — those appear "
    "only once in the source but should still be repeated with the same value "
    "on every output row, so the result stays one flat table. Match each field "
    "to the closest label or column header in the document, by meaning as well "
    "as by position. Leave a field empty if the document has no value for it "
    "rather than guessing. Skip header/title rows — only extract actual data."
)


class ExampleImage(BaseModel):
    model_config = {"arbitrary_types_allowed": True}

    image_bytes: bytes
    mime_type: str
    expected_output: str


class ExtractionResponse(BaseModel):
    data: dict
    input_tokens: int | None
    output_tokens: int | None


def extract(
    image_bytes: bytes,
    mime_type: str,
    model_name: str,
    schema: type[BaseModel],
    prompt: str = EXTRACTION_PROMPT,
    example: ExampleImage | None = None,
) -> ExtractionResponse:
    contents: list = []

    if example is not None:
        contents.append(
            "Here is an example of a similar document and the values that "
            "should be extracted from it, to show you the expected mapping "
            "between the document's layout and the output fields:"
        )
        contents.append(types.Part.from_bytes(data=example.image_bytes, mime_type=example.mime_type))
        contents.append(f"Expected extraction for the example above:\n{example.expected_output}")
        contents.append(
            "Now extract from the actual target document below, using the "
            "same field-matching approach shown in the example."
        )

    contents.append(types.Part.from_bytes(data=image_bytes, mime_type=mime_type))
    contents.append(prompt)

    response = _client.models.generate_content(
        model=model_name,
        contents=contents,
        config=types.GenerateContentConfig(
            response_mime_type="application/json",
            response_schema=schema,
        ),
    )

    usage = response.usage_metadata
    return ExtractionResponse(
        data=response.parsed.model_dump() if response.parsed else json.loads(response.text),
        input_tokens=usage.prompt_token_count if usage else None,
        output_tokens=usage.candidates_token_count if usage else None,
    )
