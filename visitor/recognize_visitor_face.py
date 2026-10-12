import cv2
import json
from datetime import datetime

from database.create_database import get_connection

# -----------------------------
# Load Visitor Model
# -----------------------------
recognizer = cv2.face.LBPHFaceRecognizer_create()
recognizer.read("trainer/visitor_trainer.yml")

# -----------------------------
# Load Labels
# -----------------------------
with open("visitor/visitor_labels.json", "r") as f:
    labels = json.load(f)

# -----------------------------
# Face Detector
# -----------------------------
face_detector = cv2.CascadeClassifier(
    cv2.data.haarcascades +
    "haarcascade_frontalface_default.xml"
)

# -----------------------------
# Camera
# -----------------------------
camera = cv2.VideoCapture(0, cv2.CAP_DSHOW)


# -----------------------------
# Mark Visitor Exit
# -----------------------------
def mark_exit(visitor_id):

    conn = get_connection()
    cursor = conn.cursor()

    print("\n========================")
    print("Recognized Visitor ID :", visitor_id)
    print("========================")

    cursor.execute("""
        SELECT id,
               person_name,
               person_type,
               person_id,
               status
        FROM face_logs
        WHERE person_id=?
        ORDER BY id DESC
    """, (visitor_id,))

    records = cursor.fetchall()

    print("Records Found:")
    print(records)

    cursor.execute("""
        UPDATE face_logs
        SET
            status=?,
            exit_time=?
        WHERE id = (

            SELECT id
            FROM face_logs

            WHERE
                person_id=?
                AND person_type='Visitor'
                AND status='INSIDE'

            ORDER BY id DESC
            LIMIT 1
        )
    """,
    (
        "OUTSIDE",
        datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        visitor_id
    ))

    conn.commit()

    if cursor.rowcount > 0:

        print("\n✅ Exit Recorded Successfully")

    else:

        print("\n❌ No Active Entry Found")

    conn.close()


print("\nLooking for Visitor Face...\n")

# -----------------------------
# Recognition Loop
# -----------------------------
while True:

    ret, frame = camera.read()

    if not ret:
        break

    gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)

    faces = face_detector.detectMultiScale(
        gray,
        scaleFactor=1.2,
        minNeighbors=5,
        minSize=(80,80)
    )

    for (x, y, w, h) in faces:

        face = gray[y:y+h, x:x+w]

        face = cv2.resize(face, (200,200))

        visitor_label, confidence = recognizer.predict(face)

        if confidence < 70:

            visitor_id = int(labels[str(visitor_label)])

            cv2.rectangle(
                frame,
                (x,y),
                (x+w,y+h),
                (0,255,0),
                2
            )

            cv2.putText(
                frame,
                f"Visitor ID : {visitor_id}",
                (x,y-10),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.8,
                (0,255,0),
                2
            )

            cv2.imshow(
                "Visitor Exit Recognition",
                frame
            )

            cv2.waitKey(1000)

            mark_exit(visitor_id)

            camera.release()
            cv2.destroyAllWindows()

            exit()

        else:

            cv2.rectangle(
                frame,
                (x,y),
                (x+w,y+h),
                (0,0,255),
                2
            )

            cv2.putText(
                frame,
                "Unknown",
                (x,y-10),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.8,
                (0,0,255),
                2
            )

    cv2.imshow(
        "Visitor Exit Recognition",
        frame
    )

    if cv2.waitKey(1) & 0xFF == ord("q"):
        break

camera.release()
cv2.destroyAllWindows()
