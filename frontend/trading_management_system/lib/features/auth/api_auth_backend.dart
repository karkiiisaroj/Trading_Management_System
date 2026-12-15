import '../../core/network/api_client.dart';
import 'auth_failure.dart';
import 'auth_session.dart';

/// Signs in against the real Django backend. Replaces [DemoAuthBackend].
abstract final class ApiAuthBackend {
  static const String _wrongLogin =
      'Incorrect username or password. Contact your broker if you need help.';

  /// Same signature as [DemoAuthBackend.authenticate].
  static Future<AuthSession> authenticate(
    String username,
    String password, {
    required UserRole portal,
  }) async {
    final api = ApiClient.instance;
    final String role;
    try {
      final login = await api.post(
        '/auth/login/',
        body: {'username': username.trim(), 'password': password},
        auth: false,
      ) as Map<String, dynamic>;

      role = (login['role'] as String?) ?? '';
      api.tokens.access = login['access'] as String?;
      api.tokens.refresh = login['refresh'] as String?;
    } on ApiException catch (e) {
      if (e.isNetworkError) throw AuthFailure(e.message);
      if (e.statusCode == 401 &&
          e.message.toLowerCase().contains('not active')) {
        throw const AuthFailure(
          'This account is inactive. Contact your broker to reactivate it.',
        );
      }
      throw const AuthFailure(_wrongLogin);
    }

    final UserRole parsed = switch (role) {
      'INVESTOR' => UserRole.investor,
      'BROKER' => UserRole.broker,
      _ => UserRole.administrator,
    };

    // Administrators use Django Admin (BR-A01).
    if (parsed == UserRole.administrator) {
      api.tokens.clear();
      throw const AuthFailure(
        'Administrators sign in through the admin portal.',
      );
    }
    // A broker on the investor login (or the reverse) sees the generic error.
    if (parsed != portal) {
      api.tokens.clear();
      throw const AuthFailure(_wrongLogin);
    }

    try {
      final me = await api.get('/auth/me/') as Map<String, dynamic>;
      final investor = me['investor'] as Map<String, dynamic>?;
      final broker = me['broker'] as Map<String, dynamic>?;

      final fullName =
          '${me['first_name'] ?? ''} ${me['last_name'] ?? ''}'.trim();
      final name = fullName.isNotEmpty
          ? fullName
          : (broker?['name'] as String?) ?? me['username'] as String;

      return AuthSession(
        username: me['username'] as String,
        role: parsed,
        displayName: name,
        clientId: investor?['client_id'] as String?,
        brokerCode: broker?['broker_code'] as String?,
      );
    } on ApiException catch (e) {
      api.tokens.clear();
      throw AuthFailure(e.message);
    }
  }

  /// Call when the person signs out.
  static Future<void> signOut() async {
    final api = ApiClient.instance;
    final refresh = api.tokens.refresh;
    try {
      if (refresh != null) {
        await api.post('/auth/logout/', body: {'refresh': refresh});
      }
    } catch (_) {
      // Signing out locally must always work, even without a connection.
    } finally {
      api.tokens.clear();
    }
  }
}
