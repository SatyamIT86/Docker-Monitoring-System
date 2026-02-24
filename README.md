# 🐳 Docker Container Alert System

A production-ready Docker container monitoring system that sends real-time push notifications via Firebase Cloud Messaging (FCM). Monitor container lifecycle events, track CPU/Memory usage, and get instant alerts on your devices.

![Architecture](https://img.shields.io/badge/Architecture-Event--Driven-blue)
![Backend](https://img.shields.io/badge/Backend-FastAPI-green)
![Client](https://img.shields.io/badge/Client-Flutter-blue)
![Notifications](https://img.shields.io/badge/Notifications-FCM-orange)

## 📸 Screenshots

### 🖥️ Main Dashboard & Alert History

<p align="center">
  <img src="Screenshots/home.png" width="250" />
  <img src="Screenshots/active-containers.png" width="250" />
  <img src="Screenshots/alert-history.png" width="250" />
</p>

### ⚠️ Real-Time Alerts & Notifications

<p align="center">
  <img src="Screenshots/all-alerts.png" width="250" />
  <img src="Screenshots/high-cpu.png" width="250" />
  <img src="Screenshots/critical-push.png" width="250" />
</p>

### 📱 Push Notifications in Action

<p align="center">
  <img src="Screenshots/push-notifications-info.png" width="250" />
  <img src="Screenshots/push-notifications-critical.png" width="250" />
</p>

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

### 1️⃣ Clone the Repository
```bash
git clone https://github.com/YOUR_USERNAME/docker_alert_system.git
cd docker_alert_system
```

### 2️⃣ Firebase Project Setup (Required for Push)
Because Firebase credentials are secure and ignored by git, you must supply your own to run this application:
1.  Go to the [Firebase Console](https://console.firebase.google.com).
2.  Click **Add Project** and follow the setup wizard.
3.  **Service Account (Backend)**:
    *   Navigate to **Project Settings** -> **Service Accounts**.
    *   Click **Generate new private key**.
    *   Create a `credentials` folder in the project root: `mkdir credentials`
    *   Save the downloaded JSON file as `credentials/firebase-service-account.json`.
4.  **FCM Configuration (Frontend)**:
    *   In the Firebase console, add an **Android app** to your project (Package name: `com.example.docker_alert_system`).
    *   Download the `google-services.json` file.
    *   Place it in the `android/app/` directory of this project.

### 3️⃣ Backend Environment Setup
You must configure your backend environment variables to start the server.

1. Navigate to the backend directory: `cd backend`
2. Copy the example environment file:
   * Windows: `copy .env.example .env`
   * Mac/Linux: `cp .env.example .env`
3. Open `.env` and adjust the variables if needed. By default, it expects the `credentials` folder from the previous step.

### 4️⃣ Install and Run Backend
The backend requires access to the Docker socket. Make sure Docker Desktop / Docker daemon is running!

```bash
# From the backend directory
python -m venv venv

# On Windows:
venv\Scripts\activate
# On Mac/Linux:
source venv/bin/activate

pip install -r requirements.txt

# Run the backend (it will start on port 8080)
python main.py
```

### 5️⃣ Install and Run Flutter Client
Ensure you have the Flutter SDK installed and environment variables set. Open a *new* terminal window.

```bash
# From the docker_alert_system directory
flutter pub get

# To run on Android (Emulator or Device)
flutter run

# To run on Windows Desktop (Monitor Mode only)
flutter run -d windows
```

---

## 📱 Platform Configuration & Testing

### 🧪 Android Emulator (Recommended for Testing)
*   **Requirements**: Emulator must be running **Google Play Services**.
*   **Networking**: The app automatically uses `http://10.0.2.2:8080`. This alias points to your host computer's `localhost`.
*   **Success Check**: You should see container data within 1-2 seconds of launching.

### 💻 Windows Desktop (Monitor Mode)
*   **How it works**: Since native push is disabled, the app stays connected via REST.
*   **How to check**: Open the **Alert History** screen. Any container event (like `docker stop`) will appear in the list instantly.
*   **Use Case**: Perfect for a secondary monitor dashboard while developing.

### 📲 Physical Android Devices
1.  Connect phone and PC to the **same Wi-Fi**.
2.  Run `ipconfig` on your PC and copy the **IPv4 Address**.
3.  Open the App Settings on your phone.
4.  Update the **Backend URL** to `http://YOUR_IP:8080`.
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

