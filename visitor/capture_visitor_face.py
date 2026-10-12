import cv2
import os
import time

def capture_visitor_face(visitor_id, save_folder="captures"):

    save_folder = os.path.join(
        "dataset",
        "visitors",
        str(visitor_id)
    )

    os.makedirs(save_folder, exist_ok=True)

    camera = cv2.VideoCapture(0, cv2.CAP_DSHOW)

    detector = cv2.CascadeClassifier(
        cv2.data.haarcascades +
        "haarcascade_frontalface_default.xml"
    )

    captured = 0
    last_capture = time.time()

    while True:

        ret, frame = camera.read()

        if not ret:
            break

        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)

        faces = detector.detectMultiScale(
            gray,
            scaleFactor=1.2,
            minNeighbors=5,
            minSize=(80, 80)
        )

        for (x, y, w, h) in faces:

            cv2.rectangle(frame, (x, y), (x+w, y+h), (0, 255, 0), 2)

            current = time.time()

            # Capture one image every 0.5 seconds
            if current - last_capture >= 0.5:

                face = gray[y:y+h, x:x+w]
                face = cv2.resize(face, (200, 200))

                captured += 1
                print(f"Captured Image : {captured}")

                cv2.imwrite(
                    os.path.join(save_folder, f"{captured}.jpg"),
                    face
                )

                cv2.putText(
                    frame,
                    "Image Saved",
                    (20, 80),
                    cv2.FONT_HERSHEY_SIMPLEX,
                    1,
                    (0, 255, 255),
                    2
                )

                last_capture = current

        cv2.putText(
            frame,
            f"Captured : {captured}/20",
            (20, 40),
            cv2.FONT_HERSHEY_SIMPLEX,
            1,
            (0, 255, 0),
            2
        )

        cv2.imshow("Visitor Face Capture", frame)

        # Auto close after 20 images
        if captured >= 20:
            break

        # Also allow manual quit with 'q'
        if cv2.waitKey(1) & 0xFF == ord('q'):
            break

    print("Total Images:", captured)

    camera.release()
    cv2.destroyAllWindows()

    return captured >= 20


if __name__ == "__main__":
    ok = capture_visitor_face(31)
    print("Success:", ok)