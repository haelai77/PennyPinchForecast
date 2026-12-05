"""A made-up Chase statement in the real layout, as text, PDF bytes and CSV bytes.

No real data: payees and amounts are invented. The running balance adds up, like a real one.
"""

STATEMENT_LINES = [
    "Test Pot statement Account number: 12345678",
    "Sort code: 00-00-00",
    "01 October 2026 - 31 October 2026",
    "Date Transaction details Amount Balance",
    "01 Oct 2026 Opening balance £1,000.00",
    "01 Oct 2026 Corner Shop -£3.50 £996.50",
    "Purchase",
    "01 Oct 2026 Corner Shop -£3.50 £993.00",
    "Purchase",
    "02 Oct 2026 To Example Lettings LTD - 123 -£900.00 £93.00",
    "Payment",
    "15 Oct 2026 Phone Co - 999/001 -£6.00 £87.00",
    "Direct Debit",
    "28 Oct 2026 From Employer LTD - MR T TEST +£2,500.00 £2,587.00",
    "Payment",
    "31 Oct 2026 Closing balance £2,587.00",
]

CSV_WITH_AMOUNT = b"""Date,Transaction details,Type,Amount,Balance
02/10/2026,To Example Lettings LTD - 123,Payment,-900.00,93.00
01/10/2026,Corner Shop,Purchase,-3.50,993.00
01/10/2026,Corner Shop,Purchase,-3.50,996.50
"""


def text_pdf(lines: list[str]) -> bytes:
    """A one-page PDF with each string on its own line, the way Chase's text comes out."""

    def escape(line: str) -> str:
        """Escape PDF string delimiters."""
        return line.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")

    body = " ".join(f"({escape(line)}) Tj T*" for line in lines)
    content = f"BT /F1 9 Tf 14 TL 30 800 Td {body} ET".encode("cp1252")  # £ is 0xA3
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Contents 4 0 R "
        b"/Resources << /Font << /F1 5 0 R >> >> >>",
        b"<< /Length %d >>\nstream\n" % len(content) + content + b"\nendstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>",
    ]
    out, offsets = bytearray(b"%PDF-1.4\n"), []
    for number, obj in enumerate(objects, start=1):
        offsets.append(len(out))
        out += b"%d 0 obj\n" % number + obj + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    out += b"".join(b"%010d 00000 n \n" % offset for offset in offsets)
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (
        len(objects) + 1,
        xref,
    )
    return bytes(out)
