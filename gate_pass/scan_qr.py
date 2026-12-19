"""Camera QR scanner for Sentinel AI Guest Passes."""

import time

import cv2


WINDOW_TITLE = "Sentinel AI - Scan Guest QR"


# ==========================================================
# QR PAYLOAD VALIDATION
# ==========================================================

def parse_guest_qr(data):
    """Return a positive visitor ID from ``GUEST|<id>``.

    The scanner deliberately accepts only the established Guest Pass format.
    Database authorization is performed later by the verification workflow.
    """

    if not isinstance(data, str):
        return None

    data = data.strip()

    if not data:
        return None

    parts = data.split("|")

    if len(parts) != 2:
        return None

    person_type = parts[0].strip()
    visitor_id_text = parts[1].strip()

    if person_type != "GUEST":
        return None

    if not visitor_id_text.isdigit():
        return None

    try:
        visitor_id = int(visitor_id_text)
    except (TypeError, ValueError):
        return None

    if visitor_id <= 0:
        return None

    return visitor_id


# ==========================================================
# CAMERA HELPER
# ==========================================================

def open_camera(camera_index):
    """Open the camera with a Windows-friendly fallback."""

    if hasattr(cv2, "CAP_DSHOW"):
        camera = cv2.VideoCapture(
            camera_index,
            cv2.CAP_DSHOW
        )

        if camera.isOpened():
            return camera

        camera.release()

    return cv2.VideoCapture(
        camera_index
    )


# ==========================================================
# DRAW HELPERS
# ==========================================================

def draw_text(
    frame,
    text,
    position,
    color,
    scale=0.65
):

    cv2.putText(
        frame,
        text,
        position,
        cv2.FONT_HERSHEY_SIMPLEX,
        scale,
        color,
        2,
        cv2.LINE_AA
    )


def draw_qr_boundary(frame, bbox, color):

    if bbox is None:
        return

    try:
        points = bbox.astype(int).reshape(-1, 2)

        for index in range(len(points)):
            start = tuple(points[index])
            end = tuple(
                points[(index + 1) % len(points)]
            )

            cv2.line(
                frame,
                start,
                end,
                color,
                3
            )

    except Exception as error:
        print(
            "Unable to draw QR boundary:",
            error
        )


# ==========================================================
# SCAN GUEST QR
# ==========================================================

def scan_qr(
    camera_index=0,
    timeout_seconds=60
):
    """Scan a Guest QR and return its positive visitor ID.

    Returns ``None`` when the user cancels, the window closes, the camera
    fails, or no valid Guest Pass is scanned before the timeout.

    This function only decodes the QR. It never approves a visitor, consumes
    a pass, or writes an entry log.
    """

    detector = cv2.QRCodeDetector()
    camera = open_camera(
        camera_index
    )

    if not camera.isOpened():
        print(
            "Error: Could not open camera for QR scanning."
        )
        camera.release()
        return None

    # Request a useful preview size. Unsupported cameras simply ignore it.
    camera.set(
        cv2.CAP_PROP_FRAME_WIDTH,
        960
    )
    camera.set(
        cv2.CAP_PROP_FRAME_HEIGHT,
        540
    )

    started_at = time.monotonic()
    invalid_message_until = 0.0
    last_decoded_data = ""
    last_decode_time = 0.0

    try:
        cv2.namedWindow(
            WINDOW_TITLE,
            cv2.WINDOW_NORMAL
        )

        while True:
            success, frame = camera.read()

            if not success or frame is None:
                print(
                    "Error: Camera frame could not be read."
                )
                return None

            now = time.monotonic()
            elapsed = now - started_at

            if (
                timeout_seconds is not None
                and timeout_seconds > 0
                and elapsed >= timeout_seconds
            ):
                print(
                    "QR scan timed out."
                )
                return None

            data, bbox, _straight_qr = (
                detector.detectAndDecode(frame)
            )

            if data:
                decoded_data = data.strip()

                # Avoid processing the same visible QR on every camera frame.
                is_repeated_frame = (
                    decoded_data == last_decoded_data
                    and now - last_decode_time < 1.0
                )

                if not is_repeated_frame:
                    last_decoded_data = decoded_data
                    last_decode_time = now

                    visitor_id = parse_guest_qr(
                        decoded_data
                    )

                    if visitor_id is not None:
                        draw_qr_boundary(
                            frame,
                            bbox,
                            (0, 255, 0)
                        )

                        draw_text(
                            frame,
                            f"Valid Guest Pass - Visitor {visitor_id}",
                            (20, 105),
                            (0, 255, 0),
                            0.7
                        )

                        cv2.imshow(
                            WINDOW_TITLE,
                            frame
                        )

                        cv2.waitKey(350)
                        return visitor_id

                    invalid_message_until = now + 2.0

                draw_qr_boundary(
                    frame,
                    bbox,
                    (0, 0, 255)
                )

            draw_text(
                frame,
                "Place the approved Guest QR inside the camera view",
                (20, 35),
                (255, 255, 255),
                0.65
            )

            draw_text(
                frame,
                "Press Q or ESC to cancel",
                (20, 70),
                (255, 255, 0),
                0.6
            )

            if now < invalid_message_until:
                draw_text(
                    frame,
                    "Invalid QR - expected a Sentinel Guest Pass",
                    (20, 105),
                    (0, 0, 255),
                    0.7
                )

            if (
                timeout_seconds is not None
                and timeout_seconds > 0
            ):
                remaining = max(
                    0,
                    int(timeout_seconds - elapsed)
                )

                draw_text(
                    frame,
                    f"Time remaining: {remaining}s",
                    (20, frame.shape[0] - 20),
                    (200, 200, 200),
                    0.55
                )

            cv2.imshow(
                WINDOW_TITLE,
                frame
            )

            key = cv2.waitKey(1) & 0xFF

            if key in (
                27,
                ord("q"),
                ord("Q")
            ):
                return None

            try:
                window_visible = cv2.getWindowProperty(
                    WINDOW_TITLE,
                    cv2.WND_PROP_VISIBLE
                )

                if window_visible < 1:
                    return None

            except cv2.error:
                return None

    except cv2.error as error:
        print(
            "QR scanner error:",
            error
        )
        return None

    finally:
        camera.release()

        try:
            cv2.destroyWindow(
                WINDOW_TITLE
            )
        except cv2.error:
            cv2.destroyAllWindows()


# ==========================================================
# RUN DIRECTLY
# ==========================================================

if __name__ == "__main__":

    scanned_visitor_id = scan_qr()

    if scanned_visitor_id is None:
        print(
            "No valid Guest QR was scanned."
        )
    else:
        print(
            "Scanned Visitor ID:",
            scanned_visitor_id
        )
