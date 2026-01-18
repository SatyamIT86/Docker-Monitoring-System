/// API Service for Docker Alert System Backend
///
/// Handles all HTTP communication with the backend API including
/// token registration, container listing, and alert retrieval.

import 'dart:convert';
import 'dart:io';
import 'package:flutter/foundation.dart';

/// API response wrapper
class ApiResponse<T> {
  final bool success;
  final T? data;
  final String? error;
  final int statusCode;

  ApiResponse({
    required this.success,
    this.data,
    this.error,
    required this.statusCode,
  });
}

/// Docker Container model
class DockerContainer {
  final String containerId;
  final String containerName;
  final String imageName;
  final String status;
  final DateTime? createdAt;
  final DateTime? startedAt;
  final Map<String, dynamic> ports;
  final Map<String, String> labels;

  DockerContainer({
    required this.containerId,
    required this.containerName,
    required this.imageName,
    required this.status,
    this.createdAt,
    this.startedAt,
    this.ports = const {},
    this.labels = const {},
  });

  factory DockerContainer.fromJson(Map<String, dynamic> json) {
    return DockerContainer(
      containerId: json['container_id'] ?? '',
      containerName: json['container_name'] ?? '',
      imageName: json['image_name'] ?? '',
      status: json['status'] ?? 'unknown',
      createdAt: json['created_at'] != null
          ? DateTime.tryParse(json['created_at'])
          : null,
      startedAt: json['started_at'] != null
          ? DateTime.tryParse(json['started_at'])
          : null,
      ports: Map<String, dynamic>.from(json['ports'] ?? {}),
      labels: Map<String, String>.from(json['labels'] ?? {}),
    );
  }

  bool get isRunning => status.toLowerCase() == 'running';
}

/// Alert model
class Alert {
  final String id;
  final String title;
  final String body;
  final String alertType;
  final String? containerId;
  final String? containerName;
  final String severity;
  final DateTime timestamp;
  final Map<String, dynamic> data;
  final bool acknowledged;

  Alert({
    required this.id,
    required this.title,
    required this.body,
    required this.alertType,
    this.containerId,
    this.containerName,
    required this.severity,
    required this.timestamp,
    this.data = const {},
    this.acknowledged = false,
  });

  factory Alert.fromJson(Map<String, dynamic> json) {
    return Alert(
      id: json['id'] ?? '',
      title: json['title'] ?? '',
      body: json['body'] ?? '',
      alertType: json['alert_type'] ?? '',
      containerId: json['container_id'],
      containerName: json['container_name'],
      severity: json['severity'] ?? 'info',
      timestamp: json['timestamp'] != null
          ? DateTime.parse(json['timestamp'])
          : DateTime.now(),
      data: Map<String, dynamic>.from(json['data'] ?? {}),
      acknowledged: json['acknowledged'] ?? false,
    );
  }

  /// Get severity color
  int get severityColor {
    switch (severity.toLowerCase()) {
      case 'critical':
        return 0xFFF44336; // Red
      case 'warning':
        return 0xFFFF9800; // Orange
      case 'info':
      default:
        return 0xFF2196F3; // Blue
    }
  }

  /// Get severity icon
  String get severityIcon {
    switch (severity.toLowerCase()) {
      case 'critical':
        return '🔴';
      case 'warning':
        return '🟠';
      case 'info':
      default:
        return '🔵';
    }
  }
}

/// Health status model
class HealthStatus {
  final String status;
  final String version;
  final bool dockerConnected;
  final bool firebaseConfigured;
  final int registeredTokens;
  final double uptimeSeconds;

  HealthStatus({
    required this.status,
    required this.version,
    required this.dockerConnected,
    required this.firebaseConfigured,
    required this.registeredTokens,
    required this.uptimeSeconds,
  });

  factory HealthStatus.fromJson(Map<String, dynamic> json) {
    return HealthStatus(
      status: json['status'] ?? 'unknown',
      version: json['version'] ?? '0.0.0',
      dockerConnected: json['docker_connected'] ?? false,
      firebaseConfigured: json['firebase_configured'] ?? false,
      registeredTokens: json['registered_tokens'] ?? 0,
      uptimeSeconds: (json['uptime_seconds'] ?? 0).toDouble(),
    );
  }

  bool get isHealthy => status == 'healthy';
}

/// API Service for backend communication
class ApiService {
  static final ApiService _instance = ApiService._internal();
  factory ApiService() => _instance;
  ApiService._internal();

  // Configuration
  String _baseUrl = getDefaultBaseUrl();
  String? _apiKey;
  HttpClient? _httpClient;

  /// Get the current base URL
  String get baseUrl => _baseUrl;

  /// Get the default base URL based on platform/environment
  static String getDefaultBaseUrl() {
    if (kIsWeb) {
      return 'http://localhost:8000';
    }
    
    // Android Emulator uses 10.0.2.2 to access the host machine
    if (defaultTargetPlatform == TargetPlatform.android) {
      // NOTE: This works for emulators. 
      // For physical devices, you must use your computer's local IP (e.g., 192.168.1.5)
      return 'http://10.0.2.2:8000';
    }

    return 'http://localhost:8000';
  }

  /// Configure the API service
  void configure({required String baseUrl, String? apiKey}) {
    _baseUrl = baseUrl.endsWith('/') ? baseUrl.substring(0, baseUrl.length - 1) : baseUrl;
    _apiKey = apiKey;
    _httpClient = HttpClient()..connectionTimeout = const Duration(seconds: 10);
    debugPrint('ApiService configured: $_baseUrl');
  }

  /// Get HTTP headers
  Map<String, String> get _headers {
    final headers = {
      'Content-Type': 'application/json',
      'Accept': 'application/json',
    };
    if (_apiKey != null && _apiKey!.isNotEmpty) {
      headers['X-API-Key'] = _apiKey!;
    }
    return headers;
  }

  /// Make HTTP GET request
  Future<ApiResponse<T>> _get<T>(
    String endpoint,
    T Function(dynamic json) parser,
  ) async {
    try {
      final url = Uri.parse('$_baseUrl$endpoint');
      debugPrint('🌐 GET Request to: $url');
      final request = await _httpClient!.getUrl(url);
      _headers.forEach((key, value) => request.headers.add(key, value));
      
      final response = await request.close();
      final responseBody = await response.transform(utf8.decoder).join();
      
      if (response.statusCode >= 200 && response.statusCode < 300) {
        final json = jsonDecode(responseBody);
        return ApiResponse(
          success: true,
          data: parser(json),
          statusCode: response.statusCode,
        );
      } else {
        final errorJson = jsonDecode(responseBody);
        return ApiResponse(
          success: false,
          error: errorJson['error'] ?? errorJson['detail'] ?? 'Unknown error',
          statusCode: response.statusCode,
        );
      }
    } catch (e) {
      debugPrint('API GET error: $e');
      return ApiResponse(
        success: false,
        error: e.toString(),
        statusCode: 0,
      );
    }
  }

  /// Make HTTP POST request
  Future<ApiResponse<T>> _post<T>(
    String endpoint,
    Map<String, dynamic> body,
    T Function(dynamic json) parser,
  ) async {
    try {
      final request = await _httpClient!.postUrl(Uri.parse('$_baseUrl$endpoint'));
      _headers.forEach((key, value) => request.headers.add(key, value));
      request.write(jsonEncode(body));
      
      final response = await request.close();
      final responseBody = await response.transform(utf8.decoder).join();
      
      if (response.statusCode >= 200 && response.statusCode < 300) {
        final json = jsonDecode(responseBody);
        return ApiResponse(
          success: true,
          data: parser(json),
          statusCode: response.statusCode,
        );
      } else {
        final errorJson = jsonDecode(responseBody);
        return ApiResponse(
          success: false,
          error: errorJson['error'] ?? errorJson['detail'] ?? 'Unknown error',
          statusCode: response.statusCode,
        );
      }
    } catch (e) {
      debugPrint('API POST error: $e');
      return ApiResponse(
        success: false,
        error: e.toString(),
        statusCode: 0,
      );
    }
  }

  /// Health check
  Future<ApiResponse<HealthStatus>> getHealth() async {
    return _get('/health', (json) => HealthStatus.fromJson(json));
  }

  /// Register FCM token with backend
  Future<ApiResponse<bool>> registerToken({
    required String token,
    String deviceType = 'android',
    Map<String, dynamic>? deviceInfo,
  }) async {
    return _post(
      '/register-token',
      {
        'token': token,
        'device_type': deviceType,
        if (deviceInfo != null) 'device_info': deviceInfo,
      },
      (json) => json['success'] == true,
    );
  }

  /// Get all containers
  Future<ApiResponse<List<DockerContainer>>> getContainers() async {
    return _get('/containers', (json) {
      final containers = json['containers'] as List;
      return containers.map((c) => DockerContainer.fromJson(c)).toList();
    });
  }

  /// Get recent alerts
  Future<ApiResponse<List<Alert>>> getAlerts({int limit = 50, String? containerId}) async {
    String endpoint = '/alerts?limit=$limit';
    if (containerId != null) {
      endpoint += '&container_id=$containerId';
    }
    return _get(endpoint, (json) {
      final alerts = json['alerts'] as List;
      return alerts.map((a) => Alert.fromJson(a)).toList();
    });
  }

  /// Send test notification
  Future<ApiResponse<Map<String, dynamic>>> sendTestNotification() async {
    return _post('/test-notification', {}, (json) => json as Map<String, dynamic>);
  }

  /// Acknowledge an alert
  Future<ApiResponse<bool>> acknowledgeAlert(String alertId) async {
    return _post('/alerts/$alertId/acknowledge', {}, (json) => json['success'] == true);
  }

  /// Get system stats
  Future<ApiResponse<Map<String, dynamic>>> getStats() async {
    return _get('/stats', (json) => json as Map<String, dynamic>);
  }
}
