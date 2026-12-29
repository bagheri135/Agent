import 'package:flutter/material.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'services/agent_api.dart';

void main() {
  runApp(const AgentAndroidApp());
}

class AgentAndroidApp extends StatelessWidget {
  const AgentAndroidApp({super.key});

  @override
  Widget build(BuildContext context) {
    return MaterialApp(
      title: 'Agent v2',
      debugShowCheckedModeBanner: false,
      theme: ThemeData.dark(useMaterial3: true).copyWith(
        colorScheme: ColorScheme.fromSeed(
          seedColor: const Color(0xFF4F46E5),
          brightness: Brightness.dark,
        ),
      ),
      home: const Directionality(
        textDirection: TextDirection.rtl,
        child: HomeShell(),
      ),
    );
  }
}

class HomeShell extends StatefulWidget {
  const HomeShell({super.key});

  @override
  State<HomeShell> createState() => _HomeShellState();
}

class _HomeShellState extends State<HomeShell> {
  final _storage = const FlutterSecureStorage();
  final _urlCtrl = TextEditingController();
  final _tokenCtrl = TextEditingController();
  final _chatCtrl = TextEditingController();
  final _providerCtrl = TextEditingController(text: 'hima');

  int _tab = 0;
  String _status = 'متصل نیست';
  List<Map<String, String>> _messages = [];
  List<dynamic> _agents = [];
  List<dynamic> _wsApprovals = [];

  AgentApiClient? get _client {
    final url = _urlCtrl.text.trim();
    final tok = _tokenCtrl.text.trim();
    if (url.isEmpty || tok.isEmpty) return null;
    return AgentApiClient(baseUrl: url, deviceToken: tok);
  }

  @override
  void initState() {
    super.initState();
    _loadSavedConnection();
  }

  Future<void> _loadSavedConnection() async {
    final savedUrl = await _storage.read(key: 'agent_base_url') ?? '';
    final savedTok = await _storage.read(key: 'agent_device_token') ?? '';
    if (!mounted) return;
    setState(() {
      _urlCtrl.text = savedUrl;
      _tokenCtrl.text = savedTok;
    });
    if (savedUrl.isNotEmpty && savedTok.isNotEmpty) {
      await _refreshData();
    }
  }

  Future<void> _saveConnection() async {
    await _storage.write(key: 'agent_base_url', value: _urlCtrl.text.trim());
    await _storage.write(key: 'agent_device_token', value: _tokenCtrl.text.trim());
    await _refreshData();
  }

  Future<void> _refreshData() async {
    final c = _client;
    if (c == null) return;
    try {
      final ag = await c.fetchAgents();
      final ap = await c.fetchWorkspaceApprovals();
      if (!mounted) return;
      setState(() {
        _agents = (ag['agents'] as List?) ?? [];
        _wsApprovals = (ap['items'] as List?) ?? [];
        _status = 'متصل — ${_agents.length} ایجنت';
      });
    } catch (e) {
      if (!mounted) return;
      setState(() => _status = 'خطای اتصال: $e');
    }
  }

  Future<void> _sendChat() async {
    final c = _client;
    final text = _chatCtrl.text.trim();
    if (c == null || text.isEmpty) return;
    setState(() {
      _messages = [..._messages, {'role': 'user', 'text': text}];
      _chatCtrl.clear();
    });
    try {
      final res = await c.sendChat(
        providerName: _providerCtrl.text.trim(),
        prompt: text,
      );
      if (!mounted) return;
      setState(() {
        _messages = [..._messages, {'role': 'assistant', 'text': '${res['text'] ?? ''}'}];
      });
    } catch (e) {
      if (!mounted) return;
      setState(() {
        _messages = [..._messages, {'role': 'error', 'text': '$e'}];
      });
    }
  }

  @override
  Widget build(BuildContext context) {
    final pages = [
      _buildAgentsTab(),
      _buildChatVoiceTab(),
      _buildApprovalsTab(),
      _buildSettingsTab(),
    ];
    return Scaffold(
      appBar: AppBar(
        title: const Text('Agent v2'),
        actions: [
          IconButton(icon: const Icon(Icons.refresh), onPressed: _refreshData),
        ],
      ),
      body: pages[_tab],
      bottomNavigationBar: NavigationBar(
        selectedIndex: _tab,
        onDestinationSelected: (i) => setState(() => _tab = i),
        destinations: const [
          NavigationDestination(icon: Icon(Icons.smart_toy_outlined), label: 'ایجنت‌ها'),
          NavigationDestination(icon: Icon(Icons.chat_bubble_outline), label: 'چت و صوت'),
          NavigationDestination(icon: Icon(Icons.verified_user_outlined), label: 'تأییدها'),
          NavigationDestination(icon: Icon(Icons.settings_outlined), label: 'اتصال'),
        ],
      ),
    );
  }

  Widget _buildAgentsTab() {
    return ListView(
      padding: const EdgeInsets.all(16),
      children: [
        Card(
          child: ListTile(
            leading: const Icon(Icons.cloud_done_outlined),
            title: Text(_status),
            subtitle: const Text('اتصال امن از طریق توکن مجزای دستگاه (Tailscale / HTTPS)'),
          ),
        ),
        const SizedBox(height: 12),
        if (_agents.isEmpty)
          const Padding(
            padding: EdgeInsets.all(16),
            child: Text('ایجنتی بارگذاری نشده. از تب اتصال توکن دستگاه را وارد کنید.'),
          ),
        ..._agents.map((a) {
          final map = a as Map<String, dynamic>;
          return Card(
            child: ListTile(
              title: Text('${map['name'] ?? map['agent_id']}'),
              subtitle: Text('وضعیت: ${map['status'] ?? 'unknown'}'),
            ),
          );
        }),
      ],
    );
  }

  Widget _buildChatVoiceTab() {
    return Column(
      children: [
        Expanded(
          child: ListView.builder(
            padding: const EdgeInsets.all(12),
            itemCount: _messages.length,
            itemBuilder: (_, i) {
              final m = _messages[i];
              final isUser = m['role'] == 'user';
              return Align(
                alignment: isUser ? Alignment.centerRight : Alignment.centerLeft,
                child: Card(
                  color: isUser ? Colors.indigo.shade700 : Colors.grey.shade800,
                  child: Padding(
                    padding: const EdgeInsets.all(10),
                    child: Text(m['text'] ?? ''),
                  ),
                ),
              );
            },
          ),
        ),
        Padding(
          padding: const EdgeInsets.all(12),
          child: Row(
            children: [
              Expanded(
                child: TextField(
                  controller: _chatCtrl,
                  decoration: const InputDecoration(
                    hintText: 'پیام به ایجنت...',
                    border: OutlineInputBorder(),
                  ),
                ),
              ),
              const SizedBox(width: 8),
              IconButton.filled(
                icon: const Icon(Icons.send),
                onPressed: _sendChat,
              ),
            ],
          ),
        ),
      ],
    );
  }

  Widget _buildApprovalsTab() {
    return ListView(
      padding: const EdgeInsets.all(16),
      children: [
        const Text('صف تأیید تغییرات فایل', style: TextStyle(fontWeight: FontWeight.bold)),
        const SizedBox(height: 8),
        if (_wsApprovals.isEmpty)
          const Text('هیچ درخواستی در صف تأیید نیست.'),
        ..._wsApprovals.map((item) {
          final ap = item as Map<String, dynamic>;
          final id = '${ap['approval_id']}';
          final pending = ap['status'] == 'pending';
          return Card(
            child: ListTile(
              title: Text('${ap['workspace_name']}/${ap['path']}'),
              subtitle: Text('وضعیت: ${ap['status']}'),
              trailing: pending
                  ? Row(
                      mainAxisSize: MainAxisSize.min,
                      children: [
                        IconButton(
                          icon: const Icon(Icons.check, color: Colors.greenAccent),
                          onPressed: () async {
                            await _client?.approveWorkspaceWrite(id);
                            await _refreshData();
                          },
                        ),
                        IconButton(
                          icon: const Icon(Icons.close, color: Colors.redAccent),
                          onPressed: () async {
                            await _client?.rejectWorkspaceWrite(id);
                            await _refreshData();
                          },
                        ),
                      ],
                    )
                  : null,
            ),
          );
        }),
      ],
    );
  }

  Widget _buildSettingsTab() {
    return ListView(
      padding: const EdgeInsets.all(16),
      children: [
        TextField(
          controller: _urlCtrl,
          decoration: const InputDecoration(
            labelText: 'آدرس سرور Agent (مثلاً آدرس Tailscale)',
            hintText: 'https://your-tailscale-host:8000',
            border: OutlineInputBorder(),
          ),
        ),
        const SizedBox(height: 12),
        TextField(
          controller: _tokenCtrl,
          obscureText: true,
          decoration: const InputDecoration(
            labelText: 'توکن مجزای دستگاه (agdev_...)',
            border: OutlineInputBorder(),
          ),
        ),
        const SizedBox(height: 12),
        TextField(
          controller: _providerCtrl,
          decoration: const InputDecoration(
            labelText: 'نام Provider چت',
            border: OutlineInputBorder(),
          ),
        ),
        const SizedBox(height: 16),
        FilledButton.icon(
          onPressed: _saveConnection,
          icon: const Icon(Icons.save),
          label: const Text('ذخیره امن و اتصال'),
        ),
      ],
    );
  }
}
