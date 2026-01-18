/// Docker Container Alert System
///
/// A real-time Docker container monitoring application that sends
/// push notifications for container events and resource threshold breaches.
///
/// Features:
/// - Docker container lifecycle monitoring
/// - CPU & Memory threshold alerts
/// - Firebase Cloud Messaging integration
/// - Real-time push notifications

import 'package:flutter/material.dart';
import 'package:flutter/foundation.dart';
import 'package:firebase_core/firebase_core.dart';
import 'firebase_options.dart';
import 'services/notification_service.dart';
import 'services/api_service.dart';
import 'screens/dashboard_screen.dart';

void main() async {
  WidgetsFlutterBinding.ensureInitialized();

  // Initialize Firebase
  await Firebase.initializeApp(
    options: DefaultFirebaseOptions.currentPlatform,
  );

  // Initialize notification service
  final notificationService = NotificationService();
  await notificationService.initialize();

  // Configure API service (automatic selection based on platform)
  final apiService = ApiService();
  apiService.configure(
    baseUrl: ApiService.getDefaultBaseUrl(),
    apiKey: null, // Set via settings screen
  );

  // Register FCM token with backend (async, don't wait)
  if (notificationService.fcmToken != null) {
    apiService.registerToken(
      token: notificationService.fcmToken!,
      deviceType: kIsWeb ? 'web' : 'android',
    ).then((result) {
      if (result.success) {
        debugPrint('✅ FCM token registered with backend');
      } else {
        debugPrint('⚠️ Failed to register FCM token: ${result.error}');
      }
    });
  }

  runApp(const DockerAlertApp());
}

class DockerAlertApp extends StatelessWidget {
  const DockerAlertApp({super.key});

  @override
  Widget build(BuildContext context) {
    return MaterialApp(
      title: 'Docker Alert System',
      debugShowCheckedModeBanner: false,
      theme: ThemeData(
        useMaterial3: true,
        brightness: Brightness.dark,
        colorScheme: ColorScheme.dark(
          primary: const Color(0xFF238636),
          secondary: const Color(0xFF58A6FF),
          surface: const Color(0xFF161B22),
          error: const Color(0xFFF85149),
        ),
        scaffoldBackgroundColor: const Color(0xFF0D1117),
        appBarTheme: const AppBarTheme(
          backgroundColor: Color(0xFF161B22),
          foregroundColor: Colors.white,
          elevation: 0,
        ),
        cardTheme: CardThemeData(
          color: const Color(0xFF161B22),
          elevation: 0,
          shape: RoundedRectangleBorder(
            borderRadius: BorderRadius.circular(12),
            side: const BorderSide(color: Color(0xFF30363D)),
          ),
        ),
        elevatedButtonTheme: ElevatedButtonThemeData(
          style: ElevatedButton.styleFrom(
            backgroundColor: const Color(0xFF238636),
            foregroundColor: Colors.white,
            shape: RoundedRectangleBorder(
              borderRadius: BorderRadius.circular(8),
            ),
          ),
        ),
        snackBarTheme: const SnackBarThemeData(
          backgroundColor: Color(0xFF161B22),
          contentTextStyle: TextStyle(color: Colors.white),
          behavior: SnackBarBehavior.floating,
        ),
        fontFamily: 'Inter',
      ),
      home: const DashboardScreen(),
    );
  }
}
