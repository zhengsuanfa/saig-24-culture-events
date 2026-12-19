"""Decode the QR code in a rendered poster from its real pixels (used by the demo 「模拟扫码」 and the judge runner).

OpenCV's classic detector can lock onto a wrong quadrilateral on a busy full-page poster (real finding: the
江滩 poster decoded to '' at 1:1 although the code itself is fine). So several decoders are tried in order and
the first non-empty value is returned as-is; callers still compare it exactly with the registration URL."""
from __future__ import annotations

from typing import Optional, Tuple


def decode_qr(png: bytes) -> Tuple[Optional[str], str]:
    import cv2
    import numpy as np

    img = cv2.imdecode(np.frombuffer(png, np.uint8), cv2.IMREAD_COLOR)
    if img is None:
        return None, "unreadable"
    attempts = [("QRCodeDetector", lambda: cv2.QRCodeDetector().detectAndDecode(img)[0])]
    if hasattr(cv2, "QRCodeDetectorAruco"):
        attempts.append(("QRCodeDetectorAruco", lambda: cv2.QRCodeDetectorAruco().detectAndDecode(img)[0]))
    for f in (0.75, 1.5):
        attempts.append((f"QRCodeDetector×{f:g}",
                         lambda f=f: cv2.QRCodeDetector().detectAndDecode(cv2.resize(img, None, fx=f, fy=f, interpolation=cv2.INTER_AREA))[0]))
    for name, run in attempts:
        try:
            val = run()
        except cv2.error:
            continue
        if val:
            return val, name
    return None, "none"
