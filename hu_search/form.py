"""The search text inside a multipart form: read it, and put another text in its place."""

from email.message import Message
from email.parser import BytesParser
from email.policy import HTTP


def text_span(body: bytes, content_type: str) -> tuple[int, int]:
    """Where the value of the one ``text`` field starts and ends. ValueError if that is not certain."""
    header = Message()
    header['Content-Type'] = content_type
    boundary = header.get_boundary()
    if not boundary:
        raise ValueError('no boundary')
    delimiter = b'\r\n--' + boundary.encode('latin-1')
    spans = []
    # the first delimiter has no line break before it when nothing precedes it
    start = body.find(delimiter[2:]) + len(delimiter) - 2
    while (end := body.find(delimiter, start)) >= 0:
        head, gap, value = body[start:end].partition(b'\r\n\r\n')
        part = BytesParser(policy=HTTP).parsebytes(head.lstrip(b'\r\n') + gap, headersonly=True)
        if part.get_param('name', header='content-disposition') == 'text':
            if part['Content-Transfer-Encoding']:
                raise ValueError('encoded text field')
            spans.append((end - len(value), end))
        start = end + len(delimiter)
    if len(spans) != 1:
        raise ValueError(f'{len(spans)} text fields')
    return spans[0]


def replaced(body: bytes, span: tuple[int, int], text: str) -> bytes:
    """Everything outside the text stays byte for byte, the language tag included (SQ4)."""
    return body[: span[0]] + text.encode() + body[span[1] :]
