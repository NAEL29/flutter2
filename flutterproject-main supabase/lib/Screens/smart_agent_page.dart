import 'package:flutter/material.dart';
import 'package:latlong2/latlong.dart';

import '../services/agent_service.dart';
import '../services/location_service.dart';

class SmartAgentPage extends StatefulWidget {
  const SmartAgentPage({super.key});

  @override
  State<SmartAgentPage> createState() => _SmartAgentPageState();
}

class _SmartAgentPageState extends State<SmartAgentPage> {
  final TextEditingController _questionController = TextEditingController();

  String answer = '';
  String toolUsed = '';
  List places = [];
  List sources = [];
  bool loading = false;
  String _status = '';
  String _error = '';
  LatLng? _position;

  @override
  void dispose() {
    _questionController.dispose();
    super.dispose();
  }

  Future<void> _execute() async {
    final question = _questionController.text.trim();
    if (loading) {
      return;
    }
    setState(() {
      answer = '';
      toolUsed = '';
      places = [];
      sources = [];
      _error = question.isEmpty ? 'Écrivez une question.' : '';
      loading = question.isNotEmpty;
      _status = 'L\'agent choisit un outil et l\'exécute…';
    });
    if (question.isEmpty) {
      return;
    }

    try {
      final data = await _runAgent(question);
      if (!mounted) {
        return;
      }
      setState(() {
        toolUsed = data['tool_used']?.toString() ?? 'none';
        answer = data['answer']?.toString() ?? '';
        places = (data['places'] as List?) ?? [];
        sources = (data['sources'] as List?) ?? [];
      });
    } on AgentException catch (error) {
      _showError(error.message);
    } on LocationException catch (error) {
      _showError(
        'GeoAssist a besoin de votre position. ${error.message}',
      );
    } finally {
      if (mounted) {
        setState(() {
          loading = false;
        });
      }
    }
  }

  /// Appelle l'agent. S'il choisit GeoAssist sans avoir de position, demande la
  /// localisation à l'utilisateur puis relance la même question.
  Future<Map<String, dynamic>> _runAgent(String question) async {
    try {
      return await AgentService.run(
        question,
        lat: _position?.latitude,
        lon: _position?.longitude,
      );
    } on AgentException catch (error) {
      if (!error.needsLocation || !mounted) {
        rethrow;
      }
    }

    setState(() {
      _status = 'Recherche de lieu : autorisez la localisation…';
    });
    final position = await LocationService.currentPosition();
    _position = position;
    if (mounted) {
      setState(() {
        _status = 'Position trouvée, recherche des lieux…';
      });
    }
    return AgentService.run(
      question,
      lat: position.latitude,
      lon: position.longitude,
    );
  }

  void _showError(String message) {
    if (!mounted) {
      return;
    }
    setState(() {
      _error = message;
    });
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(
        centerTitle: true,
        backgroundColor: Colors.teal,
        foregroundColor: Colors.white,
        title: const Text(
          'Smart Agent',
          style: TextStyle(
            color: Colors.white,
            fontSize: 30,
            fontWeight: FontWeight.bold,
          ),
        ),
      ),
      body: SafeArea(
        child: ListView(
          padding: const EdgeInsets.all(16),
          children: [
            TextField(
              controller: _questionController,
              textInputAction: TextInputAction.send,
              onSubmitted: (_) => _execute(),
              decoration: const InputDecoration(
                labelText: 'Votre question',
                hintText: 'Sur l\'EMSI, ou un lieu à trouver',
                border: OutlineInputBorder(),
              ),
            ),
            const SizedBox(height: 12),
            FilledButton.icon(
              onPressed: loading ? null : _execute,
              style: FilledButton.styleFrom(
                backgroundColor: Colors.teal,
                padding: const EdgeInsets.symmetric(vertical: 16),
              ),
              icon: const Icon(Icons.play_arrow),
              label: const Text('Exécuter', style: TextStyle(fontSize: 18)),
            ),
            const SizedBox(height: 20),
            if (loading) ...[
              const LinearProgressIndicator(color: Colors.teal),
              const SizedBox(height: 8),
              Text(_status),
            ],
            if (_error.isNotEmpty)
              Text(
                _error,
                style: TextStyle(fontSize: 16, color: Colors.red.shade700),
              ),
            if (toolUsed.isNotEmpty) ..._buildResult(),
          ],
        ),
      ),
    );
  }

  List<Widget> _buildResult() {
    final (label, icon) = switch (toolUsed) {
      'rag_search' => ('RAG (rag_search)', Icons.menu_book),
      'geo_search' => ('GeoAssist (geo_search)', Icons.map_sharp),
      _ => ('aucun', Icons.block),
    };

    return [
      Align(
        alignment: Alignment.centerLeft,
        child: Chip(
          avatar: Icon(icon, color: Colors.teal),
          label: Text('Outil choisi : $label'),
        ),
      ),
      const SizedBox(height: 12),
      SelectableText(answer, style: const TextStyle(fontSize: 17)),
      if (toolUsed == 'geo_search') ...[
        const SizedBox(height: 16),
        Text('Nombre de lieux : ${places.length}', style: _sectionStyle),
        for (final place in places) _buildPlace(place as Map<String, dynamic>),
      ],
      if (toolUsed == 'rag_search' && sources.isNotEmpty) ...[
        const SizedBox(height: 16),
        const Text('Sources :', style: _sectionStyle),
        for (final source in sources) Text('• $source'),
      ],
    ];
  }

  static const TextStyle _sectionStyle = TextStyle(
    fontSize: 18,
    fontWeight: FontWeight.bold,
  );

  Widget _buildPlace(Map<String, dynamic> place) {
    final distance = place['distance_km'] as num?;

    return Card(
      child: ListTile(
        leading: const Icon(Icons.place, color: Colors.teal),
        title: Text(place['name']?.toString() ?? 'Lieu sans nom'),
        subtitle: Text(place['description']?.toString() ?? ''),
        trailing: distance == null
            ? null
            : Text('${distance.toStringAsFixed(2)} km'),
      ),
    );
  }
}
