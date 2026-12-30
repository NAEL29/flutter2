import 'package:flutter/foundation.dart';

/// Adresse du serveur FastAPI, commune au chatbot et à la recherche de lieux.
String get serverUrl {
  if (kIsWeb || defaultTargetPlatform != TargetPlatform.android) {
    return 'http://127.0.0.1:8000';
  }
  // Téléphone Android : adresse IP du PC sur le Wi-Fi (voir ipconfig).
  return 'http://192.168.21.3:8000';
}
