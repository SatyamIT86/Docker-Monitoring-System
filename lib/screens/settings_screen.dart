/// Settings Screen - App configuration and preferences
///
/// Allows users to configure:
/// - Backend API connection
/// - Notification preferences
/// - Test notifications

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import '../services/api_service.dart';
import '../services/notification_service.dart';

class SettingsScreen extends StatefulWidget {
  const SettingsScreen({super.key});

  @override
  State<SettingsScreen> createState() => _SettingsScreenState();
}

class _SettingsScreenState extends State<SettingsScreen> {
  final ApiService _apiService = ApiService();
  final NotificationService _notificationService = NotificationService();

  // Controllers
  late final TextEditingController _baseUrlController;
  final _apiKeyController = TextEditingController();

  // State
  bool _isLoading = false;
  bool _isTesting = false;
  String? _connectionStatus;
  String? _fcmToken;

  @override
  void initState() {
    super.initState();
    _baseUrlController = TextEditingController(text: _apiService.baseUrl);
    _fcmToken = _notificationService.fcmToken;
  }

  @override
  void dispose() {
    _baseUrlController.dispose();
    _apiKeyController.dispose();
    super.dispose();
  }

  Future<void> _testConnection() async {
    setState(() {
      _isLoading = true;
      _connectionStatus = null;
    });

    // Configure API service
    _apiService.configure(
      baseUrl: _baseUrlController.text,
      apiKey: _apiKeyController.text.isNotEmpty ? _apiKeyController.text : null,
    );

    try {
      final result = await _apiService.getHealth();
      setState(() {
        _isLoading = false;
        if (result.success) {
          final health = result.data!;
          _connectionStatus =
              '✅ Connected\n'
              'Version: ${health.version}\n'
              'Docker: ${health.dockerConnected ? "Connected" : "Disconnected"}\n'
              'Firebase: ${health.firebaseConfigured ? "Configured" : "Not configured"}\n'
              'Uptime: ${(health.uptimeSeconds / 60).toStringAsFixed(1)} min';
        } else {
          _connectionStatus = '❌ Failed: ${result.error}';
        }
      });
    } catch (e) {
      setState(() {
        _isLoading = false;
        _connectionStatus = '❌ Error: $e';
      });
    }
  }

  Future<void> _registerToken() async {
    if (_fcmToken == null) {
      _showSnackBar('FCM token not available');
      return;
    }

    setState(() => _isLoading = true);

    final result = await _apiService.registerToken(
      token: _fcmToken!,
      deviceType: 'android',
    );

    setState(() => _isLoading = false);

    if (result.success) {
      _showSnackBar('✅ Token registered successfully');
    } else {
      _showSnackBar('❌ Failed: ${result.error}');
    }
  }

  Future<void> _sendTestNotification() async {
    setState(() => _isTesting = true);

    final result = await _apiService.sendTestNotification();

    setState(() => _isTesting = false);

    if (result.success) {
      _showSnackBar('✅ Test notification sent!');
    } else {
      _showSnackBar('❌ Failed: ${result.error}');
    }
  }

  void _showSnackBar(String message) {
    ScaffoldMessenger.of(context).showSnackBar(
      SnackBar(content: Text(message)),
    );
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      backgroundColor: const Color(0xFF0D1117),
      appBar: AppBar(
        backgroundColor: const Color(0xFF161B22),
        elevation: 0,
        title: const Text(
          'Settings',
          style: TextStyle(color: Colors.white),
        ),
        iconTheme: const IconThemeData(color: Colors.white),
      ),
      body: SingleChildScrollView(
        padding: const EdgeInsets.all(16),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            _buildSection(
              title: 'Backend Connection',
              children: [
                _buildTextField(
                  controller: _baseUrlController,
                  label: 'Backend URL',
                  hint: ApiService.getDefaultBaseUrl(),
                  icon: Icons.link,
                ),
                const SizedBox(height: 12),
                _buildTextField(
                  controller: _apiKeyController,
                  label: 'API Key (optional)',
                  hint: 'Enter API key',
                  icon: Icons.key,
                  obscure: true,
                ),
                const SizedBox(height: 16),
                SizedBox(
                  width: double.infinity,
                  child: ElevatedButton.icon(
                    onPressed: _isLoading ? null : _testConnection,
                    icon: _isLoading
                        ? const SizedBox(
                            width: 20,
                            height: 20,
                            child: CircularProgressIndicator(
                              strokeWidth: 2,
                              color: Colors.white,
                            ),
                          )
                        : const Icon(Icons.wifi_find),
                    label: const Text('Test Connection'),
                    style: ElevatedButton.styleFrom(
                      backgroundColor: const Color(0xFF238636),
                      foregroundColor: Colors.white,
                      padding: const EdgeInsets.symmetric(vertical: 14),
                      shape: RoundedRectangleBorder(
                        borderRadius: BorderRadius.circular(8),
                      ),
                    ),
                  ),
                ),
                if (_connectionStatus != null) ...[
                  const SizedBox(height: 16),
                  Container(
                    width: double.infinity,
                    padding: const EdgeInsets.all(16),
                    decoration: BoxDecoration(
                      color: const Color(0xFF21262D),
                      borderRadius: BorderRadius.circular(8),
                      border: Border.all(color: const Color(0xFF30363D)),
                    ),
                    child: Text(
                      _connectionStatus!,
                      style: const TextStyle(
                        color: Color(0xFF8B949E),
                        fontSize: 13,
                        fontFamily: 'monospace',
                      ),
                    ),
                  ),
                ],
              ],
            ),
            const SizedBox(height: 24),
            _buildSection(
              title: 'Push Notifications',
              children: [
                _buildInfoCard(
                  icon: Icons.key,
                  title: 'FCM Token',
                  value: _fcmToken != null
                      ? '${_fcmToken!.substring(0, 30)}...'
                      : 'Not available',
                  action: _fcmToken != null
                      ? IconButton(
                          icon: const Icon(Icons.copy, size: 20),
                          color: const Color(0xFF58A6FF),
                          onPressed: () {
                            Clipboard.setData(ClipboardData(text: _fcmToken!));
                            _showSnackBar('Token copied to clipboard');
                          },
                        )
                      : null,
                ),
                const SizedBox(height: 12),
                Row(
                  children: [
                    Expanded(
                      child: ElevatedButton.icon(
                        onPressed: _isLoading ? null : _registerToken,
                        icon: const Icon(Icons.app_registration),
                        label: const Text('Register Token'),
                        style: ElevatedButton.styleFrom(
                          backgroundColor: const Color(0xFF21262D),
                          foregroundColor: Colors.white,
                          padding: const EdgeInsets.symmetric(vertical: 14),
                          shape: RoundedRectangleBorder(
                            borderRadius: BorderRadius.circular(8),
                            side: const BorderSide(color: Color(0xFF30363D)),
                          ),
                        ),
                      ),
                    ),
                    const SizedBox(width: 12),
                    Expanded(
                      child: ElevatedButton.icon(
                        onPressed: _isTesting ? null : _sendTestNotification,
                        icon: _isTesting
                            ? const SizedBox(
                                width: 20,
                                height: 20,
                                child: CircularProgressIndicator(
                                  strokeWidth: 2,
                                  color: Colors.white,
                                ),
                              )
                            : const Icon(Icons.notifications_active),
                        label: const Text('Test'),
                        style: ElevatedButton.styleFrom(
                          backgroundColor: const Color(0xFF58A6FF),
                          foregroundColor: Colors.white,
                          padding: const EdgeInsets.symmetric(vertical: 14),
                          shape: RoundedRectangleBorder(
                            borderRadius: BorderRadius.circular(8),
                          ),
                        ),
                      ),
                    ),
                  ],
                ),
              ],
            ),
            const SizedBox(height: 24),
            _buildSection(
              title: 'About',
              children: [
                _buildInfoCard(
                  icon: Icons.info_outline,
                  title: 'Docker Alert System',
                  value: 'Version 1.0.0',
                ),
                const SizedBox(height: 12),
                _buildInfoCard(
                  icon: Icons.description_outlined,
                  title: 'Description',
                  value: 'Real-time Docker container monitoring with push notifications',
                ),
              ],
            ),
          ],
        ),
      ),
    );
  }

  Widget _buildSection({
    required String title,
    required List<Widget> children,
  }) {
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Text(
          title,
          style: const TextStyle(
            color: Colors.white,
            fontSize: 18,
            fontWeight: FontWeight.bold,
          ),
        ),
        const SizedBox(height: 12),
        Container(
          width: double.infinity,
          padding: const EdgeInsets.all(16),
          decoration: BoxDecoration(
            color: const Color(0xFF161B22),
            borderRadius: BorderRadius.circular(12),
            border: Border.all(color: const Color(0xFF30363D)),
          ),
          child: Column(children: children),
        ),
      ],
    );
  }

  Widget _buildTextField({
    required TextEditingController controller,
    required String label,
    required String hint,
    required IconData icon,
    bool obscure = false,
  }) {
    return TextField(
      controller: controller,
      obscureText: obscure,
      style: const TextStyle(color: Colors.white),
      decoration: InputDecoration(
        labelText: label,
        hintText: hint,
        labelStyle: const TextStyle(color: Color(0xFF8B949E)),
        hintStyle: const TextStyle(color: Color(0xFF6E7681)),
        prefixIcon: Icon(icon, color: const Color(0xFF8B949E)),
        filled: true,
        fillColor: const Color(0xFF21262D),
        border: OutlineInputBorder(
          borderRadius: BorderRadius.circular(8),
          borderSide: const BorderSide(color: Color(0xFF30363D)),
        ),
        enabledBorder: OutlineInputBorder(
          borderRadius: BorderRadius.circular(8),
          borderSide: const BorderSide(color: Color(0xFF30363D)),
        ),
        focusedBorder: OutlineInputBorder(
          borderRadius: BorderRadius.circular(8),
          borderSide: const BorderSide(color: Color(0xFF58A6FF)),
        ),
      ),
    );
  }

  Widget _buildInfoCard({
    required IconData icon,
    required String title,
    required String value,
    Widget? action,
  }) {
    return Container(
      padding: const EdgeInsets.all(12),
      decoration: BoxDecoration(
        color: const Color(0xFF21262D),
        borderRadius: BorderRadius.circular(8),
        border: Border.all(color: const Color(0xFF30363D)),
      ),
      child: Row(
        children: [
          Container(
            width: 40,
            height: 40,
            decoration: BoxDecoration(
              color: const Color(0xFF30363D),
              borderRadius: BorderRadius.circular(8),
            ),
            child: Icon(icon, color: const Color(0xFF8B949E), size: 20),
          ),
          const SizedBox(width: 12),
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(
                  title,
                  style: const TextStyle(
                    color: Color(0xFF8B949E),
                    fontSize: 12,
                  ),
                ),
                const SizedBox(height: 2),
                Text(
                  value,
                  style: const TextStyle(
                    color: Colors.white,
                    fontSize: 14,
                  ),
                  maxLines: 2,
                  overflow: TextOverflow.ellipsis,
                ),
              ],
            ),
          ),
          if (action != null) action,
        ],
      ),
    );
  }
}
