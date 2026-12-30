import 'dart:async';

import 'package:geolocator/geolocator.dart';
import 'package:latlong2/latlong.dart';

/// Erreur de localisation avec un message prêt à afficher.
class LocationException implements Exception {
  const LocationException(this.message);

  final String message;
}

/// Position GPS, commune à Smart GeoAssist et à Smart Agent.
class LocationService {
  static Future<LatLng> currentPosition() async {
    try {
      final enabled = await Geolocator.isLocationServiceEnabled();
      if (!enabled) {
        throw const LocationServiceDisabledException();
      }

      var permission = await Geolocator.checkPermission();
      if (permission == LocationPermission.denied) {
        permission = await Geolocator.requestPermission();
      }
      if (permission == LocationPermission.denied) {
        throw const LocationException('Localisation refusée.');
      }
      if (permission == LocationPermission.deniedForever) {
        throw const LocationException(
          'Localisation refusée. Autorisez-la dans les paramètres.',
        );
      }

      final position = await Geolocator.getCurrentPosition(
        locationSettings: const LocationSettings(
          timeLimit: Duration(seconds: 20),
        ),
      );
      return LatLng(position.latitude, position.longitude);
    } on LocationException {
      rethrow;
    } on LocationServiceDisabledException {
      throw const LocationException(
        'Le GPS est désactivé. Activez la localisation.',
      );
    } on PermissionDeniedException {
      throw const LocationException('Localisation refusée.');
    } on TimeoutException {
      throw const LocationException('Position introuvable à temps. Réessayez.');
    } catch (_) {
      throw const LocationException('Impossible de récupérer votre position.');
    }
  }
}
