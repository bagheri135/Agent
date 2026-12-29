import 'dart:convert';
import 'package:http/http.dart' as http;

/// Minimal HTTP client connecting the Android app to the unified Agent v2 backend.
/// Always uses a revocable per-device bearer token issued by /api/v1/gateway/devices.
class AgentApiClient {
  AgentApiClient({required this.baseUrl, required this.deviceToken});

  final String baseUrl;
  final String deviceToken;

  Map<String, String> get _headers => {
        'Content-Type': 'application/json',
        'Authorization': 'Bearer $deviceToken',
      };

  Uri _uri(String path) {
    final cleaned = baseUrl.endsWith('/') ? baseUrl.substring(0, baseUrl.length - 1) : baseUrl;
    return Uri.parse('$cleaned$path');
  }

  Future<Map<String, dynamic>> getJson(String path) async {
    final res = await http.get(_uri(path), headers: _headers);
    if (res.statusCode < 200 || res.statusCode >= 300) {
      throw Exception('API ${res.statusCode}: ${res.body}');
    }
    return jsonDecode(res.body) as Map<String, dynamic>;
  }

  Future<Map<String, dynamic>> postJson(String path, Map<String, dynamic> body) async {
    final res = await http.post(_uri(path), headers: _headers, body: jsonEncode(body));
    if (res.statusCode < 200 || res.statusCode >= 300) {
      throw Exception('API ${res.statusCode}: ${res.body}');
    }
    return jsonDecode(res.body) as Map<String, dynamic>;
  }

  Future<Map<String, dynamic>> fetchAgents() => getJson('/api/v1/observability/agents');

  Future<Map<String, dynamic>> fetchTasks() => getJson('/api/v1/tasks?limit=30');

  Future<Map<String, dynamic>> fetchWorkspaceApprovals() => getJson('/api/v1/workspaces/approvals');

  Future<Map<String, dynamic>> approveWorkspaceWrite(String id) =>
      postJson('/api/v1/workspaces/approvals/$id/approve', {});

  Future<Map<String, dynamic>> rejectWorkspaceWrite(String id) =>
      postJson('/api/v1/workspaces/approvals/$id/reject', {});

  Future<Map<String, dynamic>> fetchPowerApprovals() => getJson('/api/v1/system/power/approvals');

  Future<Map<String, dynamic>> fetchTelegramApprovals() => getJson('/api/v1/telegram/approvals');

  Future<Map<String, dynamic>> sendVoiceStt(String audioBase64, {String language = 'fa'}) =>
      postJson('/api/v1/gateway/voice/stt', {'audio_base64': audioBase64, 'language': language});

  Future<Map<String, dynamic>> sendVoiceTts(String text, {String language = 'fa'}) =>
      postJson('/api/v1/gateway/voice/tts', {'text': text, 'language': language});

  Future<Map<String, dynamic>> sendChat({
    required String providerName,
    required String prompt,
  }) =>
      postJson('/api/v1/providers/$providerName/chat', {'prompt': prompt});
}
