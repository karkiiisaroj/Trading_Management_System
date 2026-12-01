import 'package:flutter/material.dart';
import '../../../../core/widgets/animations.dart';

// One import gives a trade screen every animation helper it needs:
// fadeUp, popIn, shine, PressScale, RevealSweep, Shake, ... plus the helpers
// below.
export '../../../../core/widgets/animations.dart';

extension TradeMotionX on Widget {
  /// Slides a bottom navigation bar up into place when the screen opens.
  Widget riseIn() => FadeSlideIn(
        delay: const Duration(milliseconds: 150),
        duration: const Duration(milliseconds: 550),
        offset: const Offset(0, 76),
        child: this,
      );
}

/// The icon of the selected bottom-navigation tab pops in.
class NavIconPop extends StatelessWidget {
  const NavIconPop({super.key, required this.selected, required this.child});

  final bool selected;
  final Widget child;

  @override
  Widget build(BuildContext context) {
    if (!selected) return child;
    return PopIn(delay: const Duration(milliseconds: 450), child: child);
  }
}

/// Shows [text] unchanged, but when it is a number (`50`, `Rs. 25,600.00`) it
/// counts up from zero to it, and glides to the new number when it changes.
/// The final text is identical to [text]; other text is shown untouched.
class TradeCountText extends StatelessWidget {
  const TradeCountText(this.text, {super.key, this.style, this.textAlign});

  final String text;
  final TextStyle? style;
  final TextAlign? textAlign;

  static final RegExp _number = RegExp(r'^(Rs\. )?(\d[\d,]*)(?:\.(\d+))?$');

  static String _group(String digits) => digits.replaceAllMapped(
        RegExp(r'\B(?=(\d{3})+(?!\d))'),
        (_) => ',',
      );

  @override
  Widget build(BuildContext context) {
    final m = _number.firstMatch(text);
    if (m == null) return Text(text, style: style, textAlign: textAlign);

    final prefix = m.group(1) ?? '';
    final wholeText = m.group(2)!;
    final fraction = m.group(3);
    final grouped = wholeText.contains(',');
    final decimals = fraction?.length ?? 0;
    final target = double.parse(
      '${wholeText.replaceAll(',', '')}${fraction == null ? '' : '.$fraction'}',
    );
    if (target == 0) return Text(text, style: style, textAlign: textAlign);

    return CountUp(
      value: target,
      builder: (context, v) {
        final parts = v.toStringAsFixed(decimals).split('.');
        final whole = grouped ? _group(parts.first) : parts.first;
        final shown = parts.length > 1 ? '$whole.${parts[1]}' : whole;
        return Text('$prefix$shown', style: style, textAlign: textAlign);
      },
    );
  }
}
