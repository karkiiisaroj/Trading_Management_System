import '../../../core/network/api_client.dart';
import '../../../core/network/api_paging.dart';
import 'broker_models.dart';
import 'broker_repository.dart';

/// The broker area, backed by the Django API.
///
/// The server decides who the broker is (from the sign-in token) and which
/// investors, accounts and securities they may see, so nothing here filters
/// by broker. Replaces [DemoBrokerRepository].
class ApiBrokerRepository implements BrokerRepository {
  ApiBrokerRepository({ApiClient? api}) : _api = api ?? ApiClient.instance;

  final ApiClient _api;

  // ---- helpers -------------------------------------------------------------

  /// Runs a call and turns server errors into the exceptions the screens know.
  Future<T> _run<T>(Future<T> Function() call) async {
    try {
      return await call();
    } on ApiException catch (e) {
      if (e.isNetworkError) rethrow;
      if (e.statusCode == 403) {
        // 403 is either "this broker is inactive" or "outside your scope".
        if (await _isInactive()) throw const BrokerInactive();
        throw const BrokerAccessDenied();
      }
      if (e.statusCode == 404) throw const BrokerAccessDenied();
      rethrow;
    }
  }

  Future<bool> _isInactive() async {
    try {
      final p = await _api.get('/broker/profile/') as Map<String, dynamic>;
      return p['is_active'] != true;
    } catch (_) {
      return false;
    }
  }

  static double _num(Object? v) =>
      v == null ? 0 : double.tryParse(v.toString()) ?? 0;

  static const _months = [
    'Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun',
    'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec',
  ];

  static DateTime? _dt(String? iso) => iso == null ? null : DateTime.tryParse(iso);

  /// `08 Oct`
  static String _short(String? iso) {
    final d = _dt(iso);
    if (d == null) return '-';
    return '${d.day.toString().padLeft(2, '0')} ${_months[d.month - 1]}';
  }

  /// `08 Oct 2026`
  static String _full(String? iso) {
    final d = _dt(iso);
    if (d == null) return '-';
    return '${_short(iso)} ${d.year}';
  }

  /// `08 Oct, 14:30`
  static String _stamp(String? iso) {
    final d = _dt(iso);
    if (d == null) return '-';
    final h = d.hour.toString().padLeft(2, '0');
    final m = d.minute.toString().padLeft(2, '0');
    return '${_short(iso)}, $h:$m';
  }

  static OrderStatus _status(String? api) => OrderStatus.values.firstWhere(
        (s) => s.apiValue == api,
        orElse: () => OrderStatus.pending,
      );

  static BrokerOrder _order(Map<String, dynamic> o) => BrokerOrder(
        orderNumber: '${o['id']}',
        clientId: '${o['client_id']}',
        symbol: '${o['symbol']}',
        action: o['order_type'] == 'SELL' ? 'Sell' : 'Buy',
        quantity: _num(o['quantity']).round(),
        price: _num(o['price']),
        status: _status(o['status'] as String?),
        date: _short(o['created_at'] as String?),
      );

  static BrokerInvestor _investor(Map<String, dynamic> i) => BrokerInvestor(
        clientId: '${i['client_id']}',
        name: '${i['full_name']}',
        email: '${i['email'] ?? ''}',
        phone: '${i['phone'] ?? ''}',
        accountNumber: '${i['account_number'] ?? ''}',
        isActive: i['is_active'] == true,
        assignedSince: _full(i['assigned_since'] as String?),
        holdingsCount: (i['holdings_count'] as num?)?.toInt() ?? 0,
      );

  // ---- BrokerRepository ------------------------------------------------------

  @override
  Future<BrokerProfile> profile() async {
    final Map<String, dynamic> p;
    try {
      p = await _api.get('/broker/profile/') as Map<String, dynamic>;
    } on ApiException catch (e) {
      if (e.statusCode == 403 || e.statusCode == 404) {
        throw const BrokerAccessDenied();
      }
      rethrow;
    }
    // An inactive broker may sign in, but only sees the inactive state.
    if (p['is_active'] != true) throw const BrokerInactive();
    return BrokerProfile(
      name: '${p['name']}',
      brokerCode: '${p['broker_code']}',
      username: '${p['username']}',
      email: '${p['email'] ?? ''}',
      phone: '${p['phone'] ?? ''}',
      assignedInvestors: (p['assigned_investors'] as num?)?.toInt() ?? 0,
    );
  }

  @override
  Future<DashboardSummary> dashboard() => _run(() async {
        final d = await _api.get('/broker/dashboard/') as Map<String, dynamic>;
        final recent = await _api.get('/broker/orders/') as Map<String, dynamic>;
        return DashboardSummary(
          assignedInvestors: (d['investors'] as num).toInt(),
          tradingAccounts: (d['trading_accounts'] as num).toInt(),
          pendingOrders: (d['pending_orders'] as num).toInt(),
          assignedSecurities: (d['securities'] as num).toInt(),
          recentOrders: [
            for (final o in (recent['results'] as List).take(5))
              _order(o as Map<String, dynamic>),
          ],
        );
      });

  @override
  Future<List<BrokerInvestor>> investors() => _run(() async => [
        for (final i in await _api.getAll('/broker/investors/')) _investor(i),
      ]);

  @override
  Future<InvestorDetails> investorDetails(String clientId) => _run(() async {
        final ref = Uri.encodeComponent(clientId);
        final investor = await _api.get('/broker/investors/$ref/')
            as Map<String, dynamic>;
        final portfolio = await _api.get('/broker/investors/$ref/portfolio/')
            as Map<String, dynamic>;
        final orders = await _api.get(
          '/broker/orders/',
          query: {'client_id': clientId},
        ) as Map<String, dynamic>;

        final holdings = [
          for (final h in (portfolio['holdings'] as List).cast<Map<String, dynamic>>())
            BrokerHolding(
              symbol: '${h['symbol']}',
              quantity: _num(h['quantity']).floor(),
              averageCost: _num(h['average_cost']),
            ),
        ];
        final recent = [
          for (final o in (orders['results'] as List).cast<Map<String, dynamic>>())
            _order(o),
        ];
        return InvestorDetails(
          investor: _investor(investor),
          holdings: holdings,
          recentOrders: recent.take(3).toList(),
          portfolioValue: _num(
            (portfolio['summary'] as Map<String, dynamic>)['total_market_value'],
          ),
          openOrders: recent.where((o) => o.status.isOpen).length,
        );
      });

  @override
  Future<List<BrokerAccount>> accounts() => _run(() async => [
        for (final a in await _api.getAll('/broker/accounts/'))
          BrokerAccount(
            accountNumber: '${a['account_number']}',
            investorName: '${a['investor_name']}',
            clientId: '${a['client_id']}',
            openOrders: (a['open_orders'] as num?)?.toInt() ?? 0,
            isActive: a['is_active'] == true,
          ),
      ]);

  @override
  Future<List<BrokerOrder>> orders() => _run(() async => [
        for (final o in await _api.getAll('/broker/orders/')) _order(o),
      ]);

  @override
  Future<BrokerOrder> updateOrderStatus(
    String orderNumber,
    OrderStatus status,
  ) =>
      _run(() async {
        try {
          final json = await _api.post(
            '/broker/orders/$orderNumber/status/',
            body: {'status': status.apiValue},
          ) as Map<String, dynamic>;
          return _order(json);
        } on ApiException catch (e) {
          // 400 = a rule refused the change; the message is safe to show.
          if (e.statusCode == 400) throw BrokerRuleViolation(e.message);
          rethrow;
        }
      });

  @override
  Future<List<BrokerTrade>> trades() => _run(() async {
        final orders = {
          for (final o in await _api.getAll('/broker/orders/'))
            '${o['id']}': _status(o['status'] as String?),
        };
        return [
          for (final t in await _api.getAll('/broker/trades/'))
            BrokerTrade(
              tradeNumber: 'T-${t['id']}',
              orderNumber: '${t['order']}',
              clientId: '${t['client_id']}',
              symbol: '${t['symbol']}',
              quantity: _num(t['quantity']).round(),
              price: _num(t['execution_price']),
              status: orders['${t['order']}'] == OrderStatus.partial
                  ? OrderStatus.partial
                  : OrderStatus.executed,
              date: _short(t['executed_at'] as String?),
            ),
        ];
      });

  @override
  Future<List<BrokerTransaction>> transactions() => _run(() async => [
        for (final t in await _api.getAll('/broker/transactions/'))
          () {
            final isBuy = t['transaction_type'] == 'BUY';
            final amount = _num(t['amount']).abs();
            return BrokerTransaction(
              transactionNumber: 'T${t['id']}',
              tradeNumber: 'T-${t['trade']}',
              clientId: '${t['client_id']}',
              symbol: '${t['symbol']}',
              isBuy: isBuy,
              // The app shows a buy as negative and a sell as positive.
              amount: isBuy ? -amount : amount,
              isCompleted: t['status'] == 'COMPLETED',
              date: _short(t['created_at'] as String?),
            );
          }(),
      ]);

  @override
  Future<List<MarketRow>> market() => _run(() async => [
        for (final m in await _api.getAll('/broker/market-data/'))
          MarketRow(
            symbol: '${m['symbol']}',
            date: _short(m['trading_date'] as String?),
            tradingDate: _full(m['trading_date'] as String?),
            open: _num(m['open_price']),
            high: _num(m['high_price']),
            low: _num(m['low_price']),
            close: _num(m['close_price']),
            volume: _num(m['volume']).round(),
          ),
      ]);

  @override
  Future<List<BrokerSecurity>> securities() => _run(() async => [
        for (final s in await _api.getAll('/broker/securities/'))
          BrokerSecurity(
            symbol: '${s['symbol']}',
            company: '${(s['company'] as Map<String, dynamic>?)?['name'] ?? s['name']}',
            type: '${s['security_type']}',
            isin: '${s['isin'] ?? ''}',
            lastClose: _num(s['last_close']),
            isActive: s['is_active'] != false,
          ),
      ]);

  static NotificationKind _kind(String? k) => switch (k) {
        'TRADE' => NotificationKind.trade,
        'IPO' => NotificationKind.ipo,
        'TRANSACTION' => NotificationKind.transaction,
        'SYSTEM' => NotificationKind.system,
        _ => NotificationKind.order,
      };

  @override
  Future<List<BrokerNotification>> notifications() => _run(() async {
        final list = await _api.get('/broker/notifications/') as List;
        return [
          for (final n in list.cast<Map<String, dynamic>>())
            BrokerNotification(
              kind: _kind(n['kind'] as String?),
              title: '${n['title']}',
              message: '${n['message']}',
              time: _stamp(n['time'] as String?),
            ),
        ];
      });

  static const _actions = {
    'SUBMITTED': 'Order submitted',
    'REJECTED': 'Order rejected',
    'EXECUTED': 'Trade executed',
    'CANCELLED': 'Order cancelled',
  };

  @override
  Future<List<BrokerActivity>> activity() => _run(() async => [
        for (final a in await _api.getAll('/broker/activity/'))
          BrokerActivity(
            time: _stamp(a['created_at'] as String?),
            action: _actions['${a['action']}'] ?? '${a['action']}',
            clientId: '${a['client_id']}',
            details: '${a['details']}',
          ),
      ]);
}
