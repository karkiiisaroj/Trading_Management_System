import 'dart:async';
import 'dart:convert';

import 'package:http/http.dart' as http;

import 'api_config.dart';

/// A failed call to the backend, with whatever the server said.
class ApiException implements Exception {
  const ApiException(this.statusCode, this.message, {this.code, this.data});

  /// HTTP status, or 0 when the server could not be reached.
  final int statusCode;

  /// Safe to show to the user.
  final String message;

  /// Machine-readable reason, e.g. `price_out_of_band` or `pin_locked`.
  final String? code;

  /// The full JSON body, for things like `attempts_remaining`.
  final Map<String, dynamic>? data;

  bool get isNetworkError => statusCode == 0;

  @override
  String toString() => 'ApiException($statusCode, $code): $message';
}

/// Holds the sign-in tokens in memory. (Secure storage comes in a later step.)
class TokenStore {
  String? access;
  String? refresh;

  bool get signedIn => access != null;

  void clear() {
    access = null;
    refresh = null;
  }
}

/// Talks to the Django API. Adds the access token, and if the server says the
/// token has expired it refreshes once and retries.
class ApiClient {
  ApiClient({http.Client? client, TokenStore? tokens})
      : _http = client ?? http.Client(),
        tokens = tokens ?? TokenStore();

  /// One shared instance for the whole app.
  static final ApiClient instance = ApiClient();

  final http.Client _http;
  final TokenStore tokens;

  Future<dynamic> get(String path, {Map<String, String>? query}) =>
      _send('GET', path, query: query);

  Future<dynamic> post(String path, {Object? body, bool auth = true}) =>
      _send('POST', path, body: body, auth: auth);

  Uri _uri(String path, Map<String, String>? query) =>
      Uri.parse('${ApiConfig.baseUrl}$path').replace(queryParameters: query);

  Future<dynamic> _send(
    String method,
    String path, {
    Map<String, String>? query,
    Object? body,
    bool auth = true,
    bool retried = false,
  }) async {
    final request = http.Request(method, _uri(path, query));
    request.headers['Accept'] = 'application/json';
    if (body != null) {
      request.headers['Content-Type'] = 'application/json';
      request.body = jsonEncode(body);
    }
    if (auth && tokens.access != null) {
      request.headers['Authorization'] = 'Bearer ${tokens.access}';
    }

    final http.Response response;
    try {
      response = await http.Response.fromStream(
        await _http.send(request).timeout(ApiConfig.timeout),
      );
    } on TimeoutException {
      throw const ApiException(0, 'The server took too long to answer.');
    } catch (_) {
      throw const ApiException(
          0, 'Cannot reach the server. Check your connection.');
    }

    // Expired access token: refresh once, then repeat the same call.
    if (response.statusCode == 401 &&
        auth &&
        !retried &&
        tokens.refresh != null &&
        await _refresh()) {
      return _send(method, path,
          query: query, body: body, auth: auth, retried: true);
    }

    return _decode(response);
  }

  Future<bool> _refresh() async {
    try {
      final response = await _http
          .post(
            _uri('/auth/refresh/', null),
            headers: {'Content-Type': 'application/json'},
            body: jsonEncode({'refresh': tokens.refresh}),
          )
          .timeout(ApiConfig.timeout);
      if (response.statusCode != 200) {
        tokens.clear();
        return false;
      }
      final json = jsonDecode(response.body) as Map<String, dynamic>;
      tokens.access = json['access'] as String?;
      // The server rotates refresh tokens, so keep the new one.
      tokens.refresh = (json['refresh'] as String?) ?? tokens.refresh;
      return tokens.access != null;
    } catch (_) {
      return false;
    }
  }

  dynamic _decode(http.Response response) {
    final text = utf8.decode(response.bodyBytes);
    dynamic json;
    if (text.isNotEmpty) {
      try {
        json = jsonDecode(text);
      } catch (_) {
        json = null;
      }
    }

    if (response.statusCode >= 200 && response.statusCode < 300) return json;

    final data = json is Map<String, dynamic> ? json : null;
    throw ApiException(
      response.statusCode,
      _messageFrom(data) ?? 'Something went wrong (${response.statusCode}).',
      code: data?['code']?.toString(),
      data: data,
    );
  }

  /// Picks a readable message out of the backend's error shapes:
  /// `{"detail": "..."}` or `{"field": ["message"]}`.
  String? _messageFrom(Map<String, dynamic>? data) {
    if (data == null) return null;
    final detail = data['detail'];
    if (detail is String && detail.isNotEmpty) return detail;
    for (final entry in data.entries) {
      final value = entry.value;
      if (value is List && value.isNotEmpty) return value.first.toString();
      if (value is String && entry.key != 'code') return value;
    }
    return null;
  }
}
