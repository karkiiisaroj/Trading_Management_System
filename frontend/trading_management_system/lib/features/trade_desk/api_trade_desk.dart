import 'dart:async';

import 'package:flutter/foundation.dart';

import '../../core/network/api_client.dart';
import '../broker/data/broker_models.dart';
import '../investor/investor/portfolio/investor_portfolio_screen.dart';
import '../investor/investor/trades/select/trade_select_screen.dart';
import 'trade_desk.dart';

/// The investor's order book, backed by the Django API.
///
/// It is a [TradeDesk], so the investor screens keep working unchanged. Reads
/// come from a local copy that [load] fills from the server; PIN approval,
/// placing and cancelling go to the server, which decides everything (the
/// app never trusts its own checks).
class ApiTradeDesk extends TradeDesk {
  ApiTradeDesk()
      : super(
          orders: const [],
          trades: const [],
          accounts: const {},
          securities: const {},
          holdings: const {},
        );

  final ApiClient _api = ApiClient.instance;

  String _clientId = '';
  List<DeskAccount> _accounts = [];
  List<BrokerOrder> _orderList = [];
  List<BrokerTrade> _tradeList = [];
  final Map<String, int> _held = {};
  final Map<String, DeskSecurity> _secs = {};
  final Map<String, OrderMeta> _metas = {};
  List<TradeSecurity> _catalog = [];
  List<PortfolioHolding> _portfolio = [];
  double _portfolioValue = 0;
  double _portfolioGain = 0;

  /// Holdings for the portfolio screen, with their cost basis.
  List<PortfolioHolding> get portfolioHoldings => List.unmodifiable(_portfolio);

  /// Total market value (last available close, not live prices).
  double get portfolioValue => _portfolioValue;

  /// Gain of market value over what was invested, in percent.
  double get portfolioGainPercent => _portfolioGain;

  /// Securities for the market and trade screens.
  List<TradeSecurity> get catalog => List.unmodifiable(_catalog);

  // ---- loading ------------------------------------------------------------

  /// Fills everything for this investor. Call after sign-in and after any
  /// change. Throws [ApiException] if the server cannot be reached.
  Future<void> load(String clientId) async {
    _clientId = clientId;

    // Start every request at once, then wait for each answer.
    final accountsCall = _all('/trading/accounts/');
    final securitiesCall = _all('/market/securities/');
    final portfolioCall = _api.get('/trading/portfolio/');
    final ordersCall = _all('/trading/orders/');
    final tradesCall = _all('/trading/trades/');

    final accountRows = await accountsCall;
    final securityRows = await securitiesCall;
    final portfolio = await portfolioCall as Map<String, dynamic>;
    final orderRows = await ordersCall;
    final tradeRows = await tradesCall;

    _accounts = [
      for (final a in accountRows)
        DeskAccount(
          accountNumber: a['account_number'] as String,
          brokerCode: a['broker_code'] as String,
          brokerName: a['broker_name'] as String,
          isActive: a['is_active'] as bool,
        ),
    ];

    _secs.clear();
    _catalog = [];
    for (final s in securityRows) {
      final symbol = s['symbol'] as String;
      final close = _num(s['last_close']);
      _secs[symbol] = DeskSecurity(symbol: symbol, lastClose: close);
      final company = s['company'] as Map<String, dynamic>?;
      _catalog.add(TradeSecurity(
        symbol: symbol,
        companyName: (company?['name'] ?? s['name']) as String,
        sector: ((company?['sector'] as String?) ?? '').isEmpty
            ? 'Other'
            : company!['sector'] as String,
        price: close,
        changePercent: _num(s['change_percent']),
        closeDate: _day(s['close_date'] as String?),
      ));
    }

    final summary = portfolio['summary'] as Map<String, dynamic>;
    _held.clear();
    _portfolio = [];
    for (final h in (portfolio['holdings'] as List).cast<Map<String, dynamic>>()) {
      final units = _num(h['quantity']).floor();
      if (units <= 0) continue;
      final symbol = h['symbol'] as String;
      _held[symbol] = units;
      _portfolio.add(PortfolioHolding(
        symbol: symbol,
        company: '${h['security_name']}',
        quantity: units,
        averageCost: _num(h['average_cost']),
      ));
    }
    _portfolioValue = _num(summary['total_market_value']);
    final invested = _num(summary['total_invested']);
    _portfolioGain = (invested > 0 && _portfolioValue > 0)
        ? (_portfolioValue - invested) / invested * 100
        : 0;

    _metas.clear();
    _orderList = [
      for (final o in orderRows) _order(o),
    ];
    final byNumber = {for (final o in _orderList) o.orderNumber: o};
    _tradeList = [
      for (final t in tradeRows) _trade(t, byNumber),
    ];

    notifyListeners();
  }

  /// Forget everything (sign out).
  void clear() {
    _clientId = '';
    _accounts = [];
    _orderList = [];
    _tradeList = [];
    _held.clear();
    _secs.clear();
    _metas.clear();
    _catalog = [];
    _portfolio = [];
    _portfolioValue = 0;
    _portfolioGain = 0;
    notifyListeners();
  }

  /// Reads every page of a list endpoint.
  Future<List<Map<String, dynamic>>> _all(String path) async {
    final out = <Map<String, dynamic>>[];
    for (var page = 1; page <= 50; page++) {
      final json = await _api.get(path, query: {'page': '$page'});
      if (json is! Map<String, dynamic>) break;
      out.addAll((json['results'] as List).cast<Map<String, dynamic>>());
      if (json['next'] == null) break;
    }
    return out;
  }

  // ---- mapping ------------------------------------------------------------

  static double _num(Object? value) =>
      value == null ? 0 : double.tryParse(value.toString()) ?? 0;

  static const _months = [
    'Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun',
    'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec',
  ];

  static String _day(String? iso) {
    if (iso == null) return '-';
    final d = DateTime.tryParse(iso);
    if (d == null) return iso;
    return '${d.day.toString().padLeft(2, '0')} ${_months[d.month - 1]}';
  }

  static OrderStatus _status(String? api) => OrderStatus.values.firstWhere(
        (s) => s.apiValue == api,
        orElse: () => OrderStatus.pending,
      );

  BrokerOrder _order(Map<String, dynamic> o) {
    final number = '${o['id']}';
    final account = _accounts.where((a) => a.accountNumber == o['account_number']);
    _metas[number] = OrderMeta(
      accountNumber: '${o['account_number']}',
      brokerCode: account.isEmpty ? '' : account.first.brokerCode,
      createdAt: _day(o['created_at'] as String?),
      reason: (o['rejection_reason'] as String?)?.isNotEmpty == true
          ? o['rejection_reason'] as String
          : null,
    );
    return BrokerOrder(
      orderNumber: number,
      clientId: _clientId,
      symbol: '${o['symbol']}',
      action: o['order_type'] == 'SELL' ? 'Sell' : 'Buy',
      quantity: _num(o['quantity']).round(),
      price: _num(o['price']),
      status: _status(o['status'] as String?),
      date: _day(o['created_at'] as String?),
    );
  }

  BrokerTrade _trade(Map<String, dynamic> t, Map<String, BrokerOrder> orders) {
    final number = '${t['order']}';
    final parent = orders[number];
    return BrokerTrade(
      tradeNumber: 'T-${t['id']}',
      orderNumber: number,
      clientId: _clientId,
      symbol: '${t['symbol']}',
      quantity: _num(t['quantity']).round(),
      price: _num(t['execution_price']),
      status: parent?.status == OrderStatus.partial
          ? OrderStatus.partial
          : OrderStatus.executed,
      date: _day(t['executed_at'] as String?),
    );
  }

  // ---- reads (same names the screens already use) -------------------------

  @override
  List<BrokerOrder> get orders => List.unmodifiable(_orderList);

  @override
  List<BrokerTrade> get trades => List.unmodifiable(_tradeList);

  @override
  List<DeskAccount> accountsOf(String clientId) =>
      clientId == _clientId ? List.unmodifiable(_accounts) : const [];

  @override
  DeskSecurity? security(String symbol) => _secs[symbol];

  @override
  bool isTradable(String symbol) => _secs.containsKey(symbol);

  @override
  List<BrokerOrder> ordersOf(String clientId) =>
      clientId == _clientId ? List.unmodifiable(_orderList) : const [];

  @override
  List<BrokerTrade> tradesOf(String clientId) =>
      clientId == _clientId ? List.unmodifiable(_tradeList) : const [];

  @override
  OrderMeta? metaOf(String orderNumber) => _metas[orderNumber];

  @override
  Map<String, int> holdingsOf(String clientId) =>
      clientId == _clientId ? Map.unmodifiable(_held) : const {};

  @override
  int heldUnits(String clientId, String symbol) =>
      clientId == _clientId ? (_held[symbol] ?? 0) : 0;

  @override
  int reservedForSale(String clientId, String symbol) {
    var reserved = 0;
    for (final o in _orderList) {
      if (o.symbol == symbol && !o.isBuy && o.status.isOpen) {
        final filled = _tradeList
            .where((t) => t.orderNumber == o.orderNumber)
            .fold<int>(0, (sum, t) => sum + t.quantity);
        reserved += o.quantity - filled;
      }
    }
    return reserved;
  }

  @override
  int openOrderCount(String clientId) =>
      _orderList.where((o) => o.status.isOpen).length;

  // ---- step 1: PIN approval -----------------------------------------------

  @override
  Future<PinResult> verifyPin({
    required String clientId,
    required String pin,
    required String fingerprint,
  }) async {
    // The app's fingerprint is "account|symbol|action|quantity|price".
    final p = fingerprint.split('|');
    try {
      final json = await _api.post('/trading/orders/authorize/', body: {
        'account_number': p[0],
        'symbol': p[1],
        'order_type': p[2].toUpperCase(),
        'quantity': p[3],
        'price': p[4],
        'pin': pin,
      }) as Map<String, dynamic>;
      return PinResult.approved(json['authorization_token'] as String);
    } on ApiException catch (e) {
      switch (e.code) {
        case 'wrong_pin':
          return PinResult.wrong(
              int.tryParse('${e.data?['attempts_remaining']}') ?? 0);
        case 'pin_locked':
          return PinResult.locked(
            DateTime.tryParse('${e.data?['locked_until']}') ??
                DateTime.now().add(const Duration(minutes: 5)),
          );
        default:
          // pin_not_set, no network, bad input: show the server's message.
          throw TradeDeskError(e.message);
      }
    }
  }

  // ---- step 2: place the order --------------------------------------------

  static const Map<String, TradeRefusal> _refusals = {
    'fractional_quantity': TradeRefusal.invalidQuantity,
    'quantity_too_large': TradeRefusal.quantityLimit,
    'value_too_large': TradeRefusal.valueLimit,
    'price_out_of_band': TradeRefusal.priceOutsideBand,
    'too_many_open_orders': TradeRefusal.tooManyOpenOrders,
    'insufficient_holding': TradeRefusal.insufficientHoldings,
    'authorization_required': TradeRefusal.authorizationRequired,
    'authorization_invalid': TradeRefusal.authorizationRequired,
    'authorization_used': TradeRefusal.authorizationRequired,
    'authorization_expired': TradeRefusal.authorizationRequired,
    'authorization_mismatch': TradeRefusal.authorizationRequired,
  };

  @override
  Future<SubmitResult> submit({
    required String clientId,
    required OrderRequest request,
  }) async {
    try {
      final json = await _api.post('/trading/orders/', body: {
        'account_number': request.accountNumber,
        'symbol': request.symbol,
        'order_type': request.isBuy ? 'BUY' : 'SELL',
        'quantity': '${request.quantity}',
        'price': request.pricePerUnit.toStringAsFixed(2),
        'request_id': request.requestId,
        'authorization_token': request.authorization,
      }) as Map<String, dynamic>;

      final number = '${json['id']}';
      // The server hands back the first order when it sees a request_id twice,
      // so an order we already know about means this call was a repeat.
      final repeat = _orderList.any((o) => o.orderNumber == number);
      await load(_clientId);
      final order = _orderList.firstWhere((o) => o.orderNumber == number);
      return repeat ? SubmitResult.repeat(order) : SubmitResult.accepted(order);
    } on ApiException catch (e) {
      return _refusal(e);
    }
  }

  Future<SubmitResult> _refusal(ApiException e) async {
    if (e.isNetworkError) throw TradeDeskError(e.message);

    TradeRefusal refusal;
    if (e.statusCode == 429) {
      refusal = TradeRefusal.rateLimited;
    } else if (e.code != null && _refusals.containsKey(e.code)) {
      refusal = _refusals[e.code]!;
    } else {
      final text = e.message.toLowerCase();
      if (text.contains('not authorised')) {
        refusal = TradeRefusal.securityNotCovered;
      } else if (text.contains('security')) {
        refusal = TradeRefusal.securityUnavailable;
      } else if (text.contains('not active') || text.contains('broker for')) {
        refusal = TradeRefusal.accountInactive;
      } else {
        refusal = TradeRefusal.accountNotOwned;
      }
    }

    // A refused business rule is kept on the server as a Rejected order.
    final orderId = e.data?['order_id'];
    BrokerOrder? rejected;
    if (orderId != null) {
      await load(_clientId);
      final match = _orderList.where((o) => o.orderNumber == '$orderId');
      if (match.isNotEmpty) rejected = match.first;
    }
    return SubmitResult.refused(refusal, order: rejected);
  }

  // ---- investor: cancel ---------------------------------------------------

  @override
  Future<CancelResult> cancel({
    required String clientId,
    required String orderNumber,
  }) async {
    var cancelled = false;
    try {
      await _api.post('/trading/orders/$orderNumber/cancel/');
      cancelled = true;
    } on ApiException catch (e) {
      if (e.isNetworkError) throw TradeDeskError(e.message);
      if (e.statusCode == 404) {
        return const CancelResult(cancelled: false, order: null);
      }
      // 400: the status no longer allows cancelling. Fall through and show it.
    }
    await load(_clientId);
    final match = _orderList.where((o) => o.orderNumber == orderNumber);
    return CancelResult(
      cancelled: cancelled,
      order: match.isEmpty ? null : match.first,
    );
  }
}
