# Smart Campus Attendance System --- Flowcharts

- **Oval / rounded shape:** Start or End
- **Rectangle:** An operation or process
- **Diamond:** A Yes/No decision
- **Arrows:** Direction of the process

---

## 1. Main Attendance Flowchart

```mermaid
flowchart TD
    A([Start]) --> B[Open Smart Campus Attendance System]
    B --> C[Connect to SQLite Database]
    C --> D[Load Student Records and Face Encodings]
    D --> E[Start Webcam]
    E --> F{Camera Available?}

    F -- No --> G[Display Camera Error]
    G --> E

    F -- Yes --> H[Capture Video Frame]
    H --> I[Detect Face]
    I --> J{Face Detected?}

    J -- No --> H
    J -- Yes --> K[Recognize Student]
    K --> L{Student Recognized?}

    L -- No --> M[Display Unknown Face]
    M --> H

    L -- Yes --> N[Check Today's Attendance]
    N --> O{Already Checked In?}

    O -- Yes --> H
    O -- No --> P[Get Current Time]
    P --> Q{After 12:45 PM?}

    Q -- No --> R[Mark as Present]
    Q -- Yes --> S[Mark as Late]

    R --> T[Save Attendance Record]
    S --> T

    T --> U{Attendance Saved?}
    U -- No --> V[Display or Log Database Error]
    V --> H

    U -- Yes --> W[Display Student and Time-In]
    W --> X[Send Parent SMS Notification]
    X --> Y[Update Teacher Website]
    Y --> Z{Continue Monitoring?}

    Z -- Yes --> H
    Z -- No --> AA[Close Camera and System]
    AA --> AB([End])
```
