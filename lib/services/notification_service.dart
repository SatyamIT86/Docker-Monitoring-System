/// Notification Service for Firebase Cloud Messaging
///
/// Handles FCM initialization, token management, and notification processing
/// for both foreground and background messages.

import 'dart:convert';
import 'package:flutter/foundation.dart';
import 'package:firebase_core/firebase_core.dart';
import 'package:firebase_messaging/firebase_messaging.dart';
import 'package:flutter_local_notifications/flutter_local_notifications.dart';
import '../firebase_options.dart';
import 'api_service.dart';

/// Background message handler - must be top-level function
@pragma('vm:entry-point')
Future<void> _firebaseMessagingBackgroundHandler(RemoteMessage message) async {
  await Firebase.initializeApp(options: DefaultFirebaseOptions.currentPlatform);
  debugPrint('=== Background message received ===');
  debugPrint('Message ID: ${message.messageId}');
  debugPrint('Title: ${message.notification?.title}');
  debugPrint('Body: ${message.notification?.body}');
  debugPrint('Data: ${message.data}');
}

/// Notification callback type
typedef NotificationCallback = void Function(RemoteMessage message);

/// Notification Service for handling FCM
class NotificationService {
  static final NotificationService _instance = NotificationService._internal();
  factory NotificationService() => _instance;
  NotificationService._internal();

  final FirebaseMessaging _messaging = FirebaseMessaging.instance;
  final FlutterLocalNotificationsPlugin _localNotifications = FlutterLocalNotificationsPlugin();
  String? _fcmToken;
  bool _initialized = false;

  // Callbacks
  NotificationCallback? onMessageReceived;
  NotificationCallback? onMessageOpenedApp;

  /// Get current FCM token
  String? get fcmToken => _fcmToken;

  /// Check if service is initialized
  bool get isInitialized => _initialized;

  /// Initialize the notification service
  Future<void> initialize() async {
    if (_initialized) return;

    // FCM is not supported on Desktop
    if (defaultTargetPlatform == TargetPlatform.windows ||
        defaultTargetPlatform == TargetPlatform.linux ||
        defaultTargetPlatform == TargetPlatform.macOS) {
      debugPrint('⚠️ FCM not supported on Desktop. Running in monitor-only mode.');
      _initialized = true;
      return;
    }

    try {
      // Set background message handler
      FirebaseMessaging.onBackgroundMessage(_firebaseMessagingBackgroundHandler);

      // Initialize local notifications
      const androidInit = AndroidInitializationSettings('@mipmap/ic_launcher');
      const initSettings = InitializationSettings(android: androidInit);
      await _localNotifications.initialize(
        initSettings,
      );

      // Create high importance channel for Android
      const channel = AndroidNotificationChannel(
        'docker_alerts', // id matches backend
        'Docker Alerts', // title
        description: 'Notifications for Docker container events',
        importance: Importance.high,
      );
      await _localNotifications
          .resolvePlatformSpecificImplementation<AndroidFlutterLocalNotificationsPlugin>()
          ?.createNotificationChannel(channel);

      // Request notification permissions
      await _requestPermissions();

      // Get FCM token
      await _getToken();

      // Listen for token refresh
      _messaging.onTokenRefresh.listen((newToken) {
        debugPrint('FCM Token refreshed: ${newToken.substring(0, 20)}...');
        _fcmToken = newToken;
        // Re-register token with backend
        ApiService().registerToken(
          token: newToken,
          deviceType: kIsWeb ? 'web' : 'android',
        ).then((result) {
          if (result.success) {
            debugPrint('✅ Refreshed FCM token registered with backend');
          } else {
            debugPrint('⚠️ Failed to register refreshed FCM token: ${result.error}');
          }
        });
      });

      // Handle foreground messages
      FirebaseMessaging.onMessage.listen(_handleForegroundMessage);

      // Handle notification tap when app is in background
      FirebaseMessaging.onMessageOpenedApp.listen(_handleMessageOpenedApp);

      // Check for initial message (app opened via notification)
      final initialMessage = await _messaging.getInitialMessage();
      if (initialMessage != null) {
        debugPrint('App opened from terminated state via notification');
        _handleMessageOpenedApp(initialMessage);
      }

      _initialized = true;
      debugPrint('✅ NotificationService initialized successfully');
    } catch (e) {
      debugPrint('❌ Failed to initialize NotificationService: $e');
      // Don't rethrow, just log, so app doesn't crash
      debugPrint('Continuing without push notifications...');
    }
  }

  /// Request notification permissions
  Future<void> _requestPermissions() async {
    final settings = await _messaging.requestPermission(
      alert: true,
      announcement: false,
      badge: true,
      carPlay: false,
      criticalAlert: true,
      provisional: false,
      sound: true,
    );

    debugPrint('Notification permission status: ${settings.authorizationStatus}');

    if (settings.authorizationStatus == AuthorizationStatus.denied) {
      debugPrint('⚠️ User denied notification permissions');
    }
  }

  /// Get FCM token
  Future<String?> _getToken() async {
    try {
      // For web, you need to pass VAPID key
      if (kIsWeb) {
        _fcmToken = await _messaging.getToken(
          vapidKey: 'YOUR_VAPID_KEY_HERE', // TODO: Add your VAPID key
        );
      } else {
        _fcmToken = await _messaging.getToken();
      }

      if (_fcmToken != null) {
        debugPrint('FCM Token: ${_fcmToken!.substring(0, 20)}...');
      }

      return _fcmToken;
    } catch (e) {
      debugPrint('Error getting FCM token: $e');
      return null;
    }
  }

  /// Refresh FCM token
  Future<String?> refreshToken() async {
    await _messaging.deleteToken();
    return await _getToken();
  }

  /// Handle foreground messages
  void _handleForegroundMessage(RemoteMessage message) {
    debugPrint('=== Foreground message received ===');
    debugPrint('Message ID: ${message.messageId}');
    debugPrint('Title: ${message.notification?.title}');
    debugPrint('Body: ${message.notification?.body}');
    debugPrint('Data: ${message.data}');

    final notification = message.notification;
    final android = message.notification?.android;

    if (notification != null && android != null && !kIsWeb) {
      const androidDetails = AndroidNotificationDetails(
        'docker_alerts',
        'Docker Alerts',
        channelDescription: 'Notifications for Docker container events',
        importance: Importance.high,
        priority: Priority.high,
        playSound: true,
        enableVibration: true,
      );

      const notificationDetails = NotificationDetails(
        android: androidDetails,
      );

      final id = DateTime.now().millisecondsSinceEpoch % 100000;

      _localNotifications.show(
        id,
        notification.title ?? 'Docker Alert',
        notification.body ?? 'New event',
        notificationDetails,
        payload: jsonEncode(message.data),
      );
    }

    // Call callback if set
    onMessageReceived?.call(message);
  }

  /// Handle message when app is opened from background
  void _handleMessageOpenedApp(RemoteMessage message) {
    debugPrint('=== App opened from notification ===');
    debugPrint('Message ID: ${message.messageId}');
    debugPrint('Data: ${message.data}');

    // Call callback if set
    onMessageOpenedApp?.call(message);
  }

  /// Parse notification data
  static Map<String, dynamic> parseNotificationData(RemoteMessage message) {
    return {
      'messageId': message.messageId,
      'title': message.notification?.title ?? 'No Title',
      'body': message.notification?.body ?? 'No Body',
      'type': message.data['type'] ?? 'unknown',
      'container': message.data['container'] ?? '',
      'containerId': message.data['container_id'] ?? '',
      'severity': message.data['severity'] ?? 'info',
      'timestamp': message.data['timestamp'] ?? DateTime.now().toIso8601String(),
      'data': message.data,
    };
  }

  /// Subscribe to a topic
  Future<void> subscribeToTopic(String topic) async {
    await _messaging.subscribeToTopic(topic);
    debugPrint('Subscribed to topic: $topic');
  }

  /// Unsubscribe from a topic
  Future<void> unsubscribeFromTopic(String topic) async {
    await _messaging.unsubscribeFromTopic(topic);
    debugPrint('Unsubscribed from topic: $topic');
  }
}
