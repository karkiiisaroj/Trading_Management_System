/// Where the Django backend lives.
///
/// The Android emulator reaches your computer at 10.0.2.2. For a physical
/// phone or another platform, pass the address when you run the app:
///
///   flutter run --dart-define=API_BASE_URL=http://192.168.1.20:8000/api/v1
abstract final class ApiConfig {
  static const String baseUrl = String.fromEnvironment(
    'API_BASE_URL',
    defaultValue: 'http://10.0.2.2:8000/api/v1',
  );

  static const Duration timeout = Duration(seconds: 20);
}
