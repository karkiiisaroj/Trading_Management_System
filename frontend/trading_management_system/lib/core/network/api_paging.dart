import 'api_client.dart';

/// Reading every page of a list endpoint.
extension ApiPaging on ApiClient {
  /// Follows `?page=N` until the server says there is no next page.
  /// Stops after [maxPages] so a broken server cannot loop forever.
  Future<List<Map<String, dynamic>>> getAll(
    String path, {
    Map<String, String>? query,
    int maxPages = 50,
  }) async {
    final out = <Map<String, dynamic>>[];
    for (var page = 1; page <= maxPages; page++) {
      final json = await get(path, query: {...?query, 'page': '$page'});
      if (json is! Map<String, dynamic>) break;
      out.addAll((json['results'] as List).cast<Map<String, dynamic>>());
      if (json['next'] == null) break;
    }
    return out;
  }
}
