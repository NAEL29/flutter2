import 'package:flutter/material.dart';
import 'package:flutter_map/flutter_map.dart';
import 'package:geolocator/geolocator.dart';
import 'package:latlong2/latlong.dart';
import 'package:url_launcher/url_launcher.dart';

import '../models/place.dart';
import '../services/geo_ai_service.dart';
import '../services/location_service.dart';

class SmartGeoAssistPage extends StatefulWidget {
  const SmartGeoAssistPage({super.key});

  @override
  State<SmartGeoAssistPage> createState() => _SmartGeoAssistPageState();
}

class _SmartGeoAssistPageState extends State<SmartGeoAssistPage> {
  final MapController _mapController = MapController();
  final TextEditingController _searchController = TextEditingController();

  // Mission 1 : lieu cliqué
  GeoPlace? selectedPlace;

  // Mission 2 : position GPS
  LatLng? userPosition;
  bool _isLocating = false;

  // Mission 3 : lieux affichés sur la carte et état de la recherche
  List<GeoPlace> visiblePlaces = places;
  bool _isSearching = false;
  String? _searchMessage;
  bool _searchFailed = false;

  @override
  void dispose() {
    _searchController.dispose();
    _mapController.dispose();
    super.dispose();
  }

  void _showMessage(String message) {
    if (!mounted) {
      return;
    }
    ScaffoldMessenger.of(context)
      ..hideCurrentSnackBar()
      ..showSnackBar(SnackBar(content: Text(message)));
  }

  // ------------------------------------------------ Mission 2 : GPS, distance

  Future<void> _locateUser() async {
    setState(() {
      _isLocating = true;
    });

    try {
      final position = await LocationService.currentPosition();
      if (!mounted) {
        return;
      }
      setState(() {
        userPosition = position;
      });
      _showOnMap([position, ...visiblePlaces.map((p) => p.position)]);
    } on LocationException catch (error) {
      _showMessage(error.message);
    } finally {
      if (mounted) {
        setState(() {
          _isLocating = false;
        });
      }
    }
  }

  /// Distance à vol d'oiseau en km, ou null s'il manque la position ou le lieu.
  double? get _distanceKm {
    final from = userPosition;
    final to = selectedPlace;
    if (from == null || to == null) {
      return null;
    }
    return Geolocator.distanceBetween(
          from.latitude,
          from.longitude,
          to.lat,
          to.lon,
        ) /
        1000;
  }

  void _showOnMap(List<LatLng> points) {
    _mapController.fitCamera(
      CameraFit.coordinates(
        coordinates: points,
        padding: const EdgeInsets.all(60),
        maxZoom: 15,
      ),
    );
  }

  // ------------------------------------------ Mission 3 : recherche intelligente

  Future<void> _search() async {
    final query = _searchController.text.trim();
    if (_isSearching) {
      return;
    }
    if (query.isEmpty) {
      setState(() {
        _searchFailed = true;
        _searchMessage = 'Écrivez ce que vous cherchez.';
      });
      return;
    }

    setState(() {
      _isSearching = true;
      _searchMessage = null;
      _searchFailed = false;
    });

    try {
      final ids = await GeoAiService.search(query);
      if (!mounted) {
        return;
      }
      final found = places.where((place) => ids.contains(place.id)).toList();
      setState(() {
        visiblePlaces = found;
        if (!found.contains(selectedPlace)) {
          selectedPlace = null;
        }
        _searchMessage = found.isEmpty
            ? 'Aucun lieu ne correspond à votre demande.'
            : '${found.length} lieu(x) trouvé(s) : '
                  '${found.map((place) => place.name).join(', ')}';
      });
    } on GeoAiException catch (error) {
      if (!mounted) {
        return;
      }
      setState(() {
        _searchFailed = true;
        _searchMessage = error.message;
      });
    } finally {
      if (mounted) {
        setState(() {
          _isSearching = false;
        });
      }
    }
  }

  void _showAllPlaces() {
    setState(() {
      _searchController.clear();
      visiblePlaces = places;
      _searchMessage = null;
      _searchFailed = false;
    });
  }

  // -------------------------------------------------- Mission 4 : itinéraire

  Future<void> _openItinerary(GeoPlace place) async {
    final uri = Uri.https('www.google.com', '/maps/dir/', {
      'api': '1',
      'destination': '${place.lat},${place.lon}',
      'travelmode': 'walking',
    });
    var opened = false;
    try {
      opened = await launchUrl(uri, mode: LaunchMode.externalApplication);
    } catch (_) {
      opened = false;
    }
    if (!opened) {
      _showMessage('Impossible d\'ouvrir Google Maps.');
    }
  }

  // --------------------------------------------------------------- interface

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(
        centerTitle: true,
        backgroundColor: Colors.purple,
        foregroundColor: Colors.white,
        title: const FittedBox(
          fit: BoxFit.scaleDown,
          child: Text(
            "Smart Geo Assistant",
            style: TextStyle(
              color: Colors.white,
              fontSize: 30,
              fontWeight: FontWeight.bold,
            ),
          ),
        ),
        actions: [
          TextButton.icon(
            onPressed: _isLocating ? null : _locateUser,
            style: TextButton.styleFrom(
              foregroundColor: Colors.white,
              disabledForegroundColor: Colors.white70,
            ),
            icon: _isLocating
                ? const SizedBox(
                    height: 18,
                    width: 18,
                    child: CircularProgressIndicator(
                      strokeWidth: 2,
                      color: Colors.white,
                    ),
                  )
                : const Icon(Icons.my_location),
            label: const Text('Ma position'),
          ),
        ],
      ),
      body: Column(
        children: [
          _buildSearchBar(),
          Expanded(child: _buildMap()),
          _buildPlaceCard(),
        ],
      ),
    );
  }

  Widget _buildSearchBar() {
    return Padding(
      padding: const EdgeInsets.all(12),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Row(
            children: [
              Expanded(
                child: TextField(
                  controller: _searchController,
                  textInputAction: TextInputAction.search,
                  onSubmitted: (_) => _search(),
                  decoration: const InputDecoration(
                    labelText: 'Que cherchez-vous ?',
                    hintText: 'Un lieu calme pour étudier',
                    border: OutlineInputBorder(),
                    isDense: true,
                  ),
                ),
              ),
              const SizedBox(width: 8),
              FilledButton(
                onPressed: _isSearching ? null : _search,
                style: FilledButton.styleFrom(backgroundColor: Colors.purple),
                child: const Text('Rechercher'),
              ),
            ],
          ),
          if (_isSearching)
            const Padding(
              padding: EdgeInsets.only(top: 12),
              child: LinearProgressIndicator(color: Colors.purple),
            ),
          if (_searchMessage != null)
            Row(
              children: [
                Expanded(
                  child: Padding(
                    padding: const EdgeInsets.only(top: 8),
                    child: Text(
                      _searchMessage!,
                      style: TextStyle(
                        fontSize: 15,
                        color: _searchFailed ? Colors.red.shade700 : null,
                      ),
                    ),
                  ),
                ),
                if (visiblePlaces.length < places.length)
                  TextButton(
                    onPressed: _isSearching ? null : _showAllPlaces,
                    child: const Text('Tout afficher'),
                  ),
              ],
            ),
        ],
      ),
    );
  }

  Widget _buildMap() {
    final position = userPosition;

    return FlutterMap(
      mapController: _mapController,
      options: const MapOptions(
        initialCenter: LatLng(33.5745, -7.598), // Casablanca
        initialZoom: 13,
      ),
      children: [
        TileLayer(
          urlTemplate: 'https://tile.openstreetmap.org/{z}/{x}/{y}.png',
          // applicationId from android/app/build.gradle.kts
          userAgentPackageName: 'com.example.flutterproject.supabase',
        ),
        MarkerLayer(
          markers: [
            ...visiblePlaces.map((place) => _buildMarker(place)),
            if (position != null)
              Marker(
                point: position,
                width: 40,
                height: 40,
                child: const Icon(
                  Icons.person_pin_circle,
                  size: 40,
                  color: Colors.blue,
                ),
                alignment: Alignment.topCenter,
              ),
          ],
        ),
        SimpleAttributionLayer.singleLink(text: '© OpenStreetMap contributors'),
      ],
    );
  }

  Marker _buildMarker(GeoPlace place) {
    final isSelected = place.id == selectedPlace?.id;

    return Marker(
      point: place.position,
      width: 48,
      height: 48,
      // The tip of the pin, not its centre, sits on the place.
      alignment: Alignment.topCenter,
      child: GestureDetector(
        onTap: () {
          setState(() {
            selectedPlace = place;
          });
        },
        child: Icon(
          Icons.location_on,
          size: 48,
          color: isSelected ? Colors.purple : Colors.red,
        ),
      ),
    );
  }

  String get _distanceText {
    final distance = _distanceKm;
    if (distance != null) {
      return 'Distance à vol d\'oiseau : ${distance.toStringAsFixed(2)} km';
    }
    if (selectedPlace == null) {
      return 'Choisissez une destination pour calculer la distance.';
    }
    return 'Appuyez sur « Ma position » pour calculer la distance.';
  }

  Widget _buildPlaceCard() {
    final place = selectedPlace;

    return SafeArea(
      top: false,
      child: Card(
        margin: const EdgeInsets.all(12),
        child: Padding(
          padding: const EdgeInsets.only(bottom: 12),
          child: Column(
            mainAxisSize: MainAxisSize.min,
            children: [
              ListTile(
                leading: const Icon(Icons.place, color: Colors.purple),
                title: Text(
                  place?.name ?? 'Aucun lieu sélectionné',
                  style: const TextStyle(
                    fontSize: 20,
                    fontWeight: FontWeight.bold,
                  ),
                ),
                subtitle: Text(
                  '${place?.description ?? 'Cliquez sur un marqueur de la carte.'}'
                  '\n$_distanceText',
                  style: const TextStyle(fontSize: 16),
                ),
                trailing: place == null ? null : Chip(label: Text(place.type)),
              ),
              FilledButton.icon(
                // Sans lieu sélectionné, onPressed est null : bouton désactivé.
                onPressed: place == null ? null : () => _openItinerary(place),
                style: FilledButton.styleFrom(backgroundColor: Colors.purple),
                icon: const Icon(Icons.directions_walk),
                label: const Text('Itinéraire'),
              ),
            ],
          ),
        ),
      ),
    );
  }
}
