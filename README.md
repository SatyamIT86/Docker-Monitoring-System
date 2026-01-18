# 🐳 Docker Container Alert System

A production-ready Docker container monitoring system that sends real-time push notifications via Firebase Cloud Messaging (FCM). Monitor container lifecycle events, track CPU/Memory usage, and get instant alerts on your devices.

![Architecture](https://img.shields.io/badge/Architecture-Event--Driven-blue)
![Backend](https://img.shields.io/badge/Backend-FastAPI-green)
![Client](https://img.shields.io/badge/Client-Flutter-blue)
![Notifications](https://img.shields.io/badge/Notifications-FCM-orange)

## 📋 Features

### Container Monitoring
- ✅ **Real-time Docker Events**: Instant detection of `start`, `stop`, `die`, `restart`, and `kill` events.
- ✅ **Resource Audit**: Track CPU and Memory usage percentages.
- ✅ **Dynamic Thresholds**: Configurable limits for triggering critical alerts.

### Smart Alerting
- ✅ **Severity Levels**: Automatic classification (Info, Warning, Critical).
- ✅ **Anti-Spam**: Built-in cooldown logic prevents duplicate notification flood.
- ✅ **Persistence**: In-memory alert history available via API.

### Cross-Platform Experience
- ✅ **Android**: Full push notification support (FCM).
- ✅ **Web**: Push support via VAPID keys.
- ✅ **Windows Desktop**: **Monitor Mode**. View live alerts and container status within the application in real-time. (Note: OS-level push notifications are disabled on Windows).

---

## 🏗️ Architecture & Data Flow

```mermaid
graph TD
    DS[Docker Socket] --> |Events| DL[Docker Listener]
    DA[Docker API] --> |Stats| RM[Resource Monitor]
    DL --> |ContainerEvent| AM[Alert Manager]
    RM --> |ResourceAlert| AM[Alert Manager]
    AM --> |Payload| FCM[Firebase Cloud Messaging]
    FCM --> |Push| FA[Flutter App]
    AM --> |History| API[FastAPI Endpoints]
    API --> |REST| FA[Flutter App]
```

1.  **Docker listener** (Python) listens to the Docker Socket events.
2.  **Resource Monitor** (Python) polls container stats via the Docker API.
3.  **Alert Manager** (Python) processes logic and decides if a notification is needed.
4.  **FastAPI** serves the data to the Flutter app.
5.  **Flutter App** uses dynamic backend detection to connect regardless of the environment.

---

## 🔒 Security & Secrets

> [!IMPORTANT]
> This project contains sensitive identifiers and requires local configuration that should **NEVER** be committed to version control.

### Protected Files (Ignored by Git)
- `credentials/firebase-service-account.json`: Your Firebase private key.
- `.env`: Backend configuration and API keys.
- `android/app/google-services.json`: Firebase Android configuration.

### How to handle Secrets:
1.  **Always** use the `.env.example` as a template for your local `.env`.
2.  **Never** remove `credentials/` from the `.gitignore`.
3.  If you accidentally commit a secret, rotate your Firebase keys immediately.

---

## 🚀 Complete Setup Walkthrough

### 1️⃣ Firebase Project Setup (Required for Push)
1.  Go to the [Firebase Console](https://console.firebase.google.com).
2.  Click **Add Project** and follow the setup wizard.
3.  **Service Account**:
    *   Navigate to **Project Settings** -> **Service Accounts**.
    *   Click **Generate new private key**.
    *   Save this file as `credentials/firebase-service-account.json`.
4.  **FCM Configuration**:
    *   Ensure **Cloud Messaging** is enabled.
    *   Download the `google-services.json` (for Android) and place it in `android/app/`.

### 2️⃣ Backend Installation
The backend requires access to the Docker socket.

```bash
# Navigate to project root
cd docker_alert_system

# Install Python dependencies
cd backend
python -m venv venv
# On Windows:
venv\Scripts\activate
# On Mac/Linux:
source venv/bin/activate

pip install -r requirements.txt

# Run the backend
python main.py
```

### 3️⃣ Flutter Client Installation
Ensure you have the Flutter SDK installed and environment variables set.

```bash
# From the project root
flutter pub get

# To run on Android (Emulator or Device)
flutter run

# To run on Windows Desktop
flutter run -d windows
```

---

## 📱 Platform Configuration & Testing

### 🧪 Android Emulator (Recommended for Testing)
*   **Requirements**: Emulator must be running **Google Play Services**.
*   **Networking**: The app automatically uses `http://10.0.2.2:8000`. This alias points to your host computer's `localhost`.
*   **Success Check**: You should see container data within 1-2 seconds of launching.

### 💻 Windows Desktop (Monitor Mode)
*   **How it works**: Since native push is disabled, the app stays connected via REST.
*   **How to check**: Open the **Alert History** screen. Any container event (like `docker stop`) will appear in the list instantly.
*   **Use Case**: Perfect for a secondary monitor dashboard while developing.

### 📲 Physical Android Devices
1.  Connect phone and PC to the **same Wi-Fi**.
2.  Run `ipconfig` on your PC and copy the **IPv4 Address**.
3.  Open the App Settings on your phone.
4.  Update the **Backend URL** to `http://YOUR_IP:8000`.
5.  Tap **Test Connection**.

---

## 📡 API Reference

| Method | Endpoint | Description |
|--------|----------|-------------|
| GET | `/health` | Check if Backend + Docker are healthy |
| GET | `/containers` | Live metadata for all running containers |
| GET | `/alerts` | Get the last 50 alerts triggered |
| POST | `/register-token` | Connect a device to FCM alerts |
| POST | `/test-notification` | Sends a "Hello World" notification |

---

## 🧪 Verify Automation (Step-by-Step)

To confirm that the system is fully automated and notifications are working:

### 1. Start the Backend
Ensure your backend logs show:
`✅ Docker event listener started`
`✅ Firebase initialized successfully`

### 2. Open the App
- Run the Flutter app on your Android Emulator.
- Navigate to **Settings** and ensure you see a valid FCM Token.
- Go back to the **Dashboard**.

### 3. Trigger a Real Event
Open your terminal on your computer and run:
```bash
# This will trigger a "Container Started" notification
docker run -d --name auto-test nginx

# This will trigger a "Container Stopped" notification
docker stop auto-test

# This will trigger a "Container Died" notification (High Severity)
docker kill auto-test
```

### 4. Observe the Result
- **Foreground**: You will see a SnackBar appear at the bottom of the app with the event title.
- **Background**: Close the app (swipe it away). Run the same `docker` commands. You should receive a system tray notification with an icon and sound.

---

## 📄 License
MIT License - Built for the community.
