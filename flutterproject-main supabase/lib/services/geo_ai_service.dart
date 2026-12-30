import 'dart:async';
import 'dart:convert';

import 'package:http/http.dart' as http;

import 'server_url.dart';

/// Erreur de recherche avec un message prêt à afficher.
class GeoAiException implements Exception {
  const GeoAiException(this.message);

  final String message;
}

class GeoAiService {
  static String get baseUrl => serverUrl;
  static const Duration timeout = Duration(seconds: 60);

  /// Envoie une phrase libre et renvoie les identifiants des lieux trouvés.
  /// La liste est vide si aucun lieu ne correspond.
  static Future<List<String>> search(String query) async {
    final uri = Uri.parse('$baseUrl/geo-search');
    final http.Response response;
    try {
      response = await http
          .post(
            uri,
            headers: {'Content-Type': 'application/json'},
            body: jsonEncode({'query': query}),
          )
          .timeout(timeout);
    } on TimeoutException {
      throw const GeoAiException(
        'Le serveur met trop de temps à répondre. Réessayez.',
      );
    } on http.ClientException {
      throw const GeoAiException(
        'Impossible de joindre le serveur FastAPI. Vérifiez qu\'il est démarré.',
      );
    }

    if (response.statusCode != 200) {
      throw GeoAiException(
        'La recherche a échoué (erreur HTTP ${response.statusCode}).',
      );
    }

    try {
      final data =
          jsonDecode(utf8.decode(response.bodyBytes)) as Map<String, dynamic>;
      return List<String>.from(data['place_ids'] as List);
    } catch (_) {
      throw const GeoAiException('Réponse du serveur illisible.');
    }
  }
}
