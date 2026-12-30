import 'dart:async';
import 'dart:convert';

import 'package:http/http.dart' as http;

import 'server_url.dart';

/// Erreur de l'agent avec un message prêt à afficher.
class AgentException implements Exception {
  const AgentException(this.message, {this.needsLocation = false});

  final String message;

  /// Vrai si l'agent a choisi GeoAssist mais n'a pas reçu de position GPS.
  final bool needsLocation;
}

class AgentService {
  static String get baseUrl => serverUrl;

  // L'agent appelle le LLM deux fois : choix de l'outil, puis exécution.
  static const Duration timeout = Duration(minutes: 3);

  static Future<Map<String, dynamic>> run(
    String question, {
    double? lat,
    double? lon,
  }) async {
    final http.Response response;
    try {
      response = await http
          .post(
            Uri.parse('$baseUrl/agent'),
            headers: {'Content-Type': 'application/json'},
            body: jsonEncode({
              'question': question,
              'latitude': lat,
              'longitude': lon,
            }),
          )
          .timeout(timeout);
    } on TimeoutException {
      throw const AgentException(
        'L\'agent met trop de temps à répondre. Réessayez.',
      );
    } on http.ClientException {
      throw const AgentException(
        'Impossible de joindre le serveur FastAPI. Vérifiez qu\'il est démarré.',
      );
    }

    Map<String, dynamic>? data;
    try {
      data = jsonDecode(utf8.decode(response.bodyBytes)) as Map<String, dynamic>;
    } catch (_) {
      data = null;
    }

    if (response.statusCode != 200) {
      final detail = data?['detail']?.toString() ?? 'Erreur du serveur';
      throw AgentException(
        '$detail (erreur HTTP ${response.statusCode}).',
        needsLocation:
            response.statusCode == 400 && detail.startsWith('Position GPS'),
      );
    }
    if (data == null) {
      throw const AgentException('Réponse du serveur illisible.');
    }
    return data;
  }
}
