from decimal import Decimal
from django.db import transaction
from django.utils import timezone
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts_auth.mixins import UserScopedMixin
from apps.learn.models import UserBadge
from .backtester import run_backtest
from .charges import calculate_charges
from .historical_loader import is_demo_data_enabled, load_historical_bars
from .models import (
    PaperAccount,
    PaperJournal,
    PaperOrder,
    PaperPosition,
    PaperWatchlist,
    StrategyRun,
)
from .price_provider import FutureDataRefusedError, get_price_provider


def _get_or_create_paper_account(user) -> PaperAccount:
    acc, _ = PaperAccount.objects.get_or_create(user=user)
    return acc


def _execute_paper_order_atomic(
    user,
    account: PaperAccount,
    order: PaperOrder,
    fill_px: Decimal,
    sim_date: str,
) -> PaperOrder:
    """Execute an order, update virtual cash, and update PaperPosition in one DB transaction."""
    turnover = Decimal(order.qty) * fill_px
    charges_info = calculate_charges(order.side, float(turnover), include_charges=True)
    charges_dec = Decimal(str(charges_info["total_charges"]))

    if order.side == "BUY":
        total_debit = turnover + charges_dec
        if account.virtual_cash < total_debit:
            order.status = "rejected"
            order.reject_reason = "Insufficient virtual cash including estimated charges."
            order.save()
            return order
        account.virtual_cash = (account.virtual_cash - total_debit).quantize(Decimal("0.01"))
        account.save(update_fields=["virtual_cash", "updated_at"])

        pos, _ = PaperPosition.objects.get_or_create(
            user=user, symbol=order.symbol, defaults={"exchange": order.exchange}
        )
        new_qty = pos.qty + order.qty
        total_cost = (Decimal(pos.qty) * pos.avg_price) + turnover
        pos.qty = new_qty
        pos.avg_price = (total_cost / Decimal(new_qty)).quantize(Decimal("0.01"))
        pos.save()
    else:
        pos = PaperPosition.objects.filter(user=user, symbol=order.symbol).first()
        if not pos or pos.qty < order.qty:
            order.status = "rejected"
            order.reject_reason = "Insufficient virtual shares to sell."
            order.save()
            return order
        proceeds = max(Decimal("0.00"), turnover - charges_dec)
        account.virtual_cash = (account.virtual_cash + proceeds).quantize(Decimal("0.01"))
        account.save(update_fields=["virtual_cash", "updated_at"])

        pos.qty -= order.qty
        if pos.qty == 0:
            pos.delete()
        else:
            pos.save(update_fields=["qty", "updated_at"])

    order.status = "executed"
    order.fill_price = fill_px
    order.charges = charges_dec
    order.executed_at = timezone.now()
    order.sim_date = sim_date
    order.save()

    UserBadge.objects.get_or_create(
        user=user,
        badge_code="first_paper_trade",
        defaults={"title": "First Paper Trade"},
    )
    return order


class LabSymbolsView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        q = request.query_params.get("q", "")
        provider = get_price_provider("historical")
        return Response(
            {
                "symbols": provider.searchSymbols(q),
                "is_synthetic": is_demo_data_enabled(),
            }
        )


class LabQuoteView(UserScopedMixin, APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        symbol = (request.query_params.get("symbol") or "NIFTY50").strip().upper()
        mode = (request.query_params.get("mode") or "historical").strip().lower()
        account = _get_or_create_paper_account(request.user)
        as_of = account.sim_date if mode == "historical" else None
        provider = get_price_provider(mode)
        try:
            quote = provider.getQuote(symbol, as_of_date=as_of)
            candles = provider.getCandles(symbol, as_of_date=as_of)
            return Response({"quote": quote, "candles": candles})
        except FutureDataRefusedError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        except Exception as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_400_BAD_REQUEST)


class PaperStateView(UserScopedMixin, APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        account = _get_or_create_paper_account(request.user)
        provider = get_price_provider("historical")
        positions = list(self.get_user_queryset(PaperPosition))
        pos_out = []
        total_holdings_val = 0.0

        for p in positions:
            try:
                q = provider.getQuote(p.symbol, as_of_date=account.sim_date)
                cur_px = float(q["price"])
            except Exception:
                cur_px = float(p.avg_price)
            inv = round(p.qty * float(p.avg_price), 2)
            cur = round(p.qty * cur_px, 2)
            pnl = round(cur - inv, 2)
            pnl_pct = round((pnl / inv) * 100.0, 2) if inv > 0 else 0.0
            total_holdings_val += cur
            pos_out.append(
                {
                    "symbol": p.symbol,
                    "exchange": p.exchange,
                    "qty": p.qty,
                    "avg_price": float(p.avg_price),
                    "current_price": cur_px,
                    "invested": inv,
                    "current_value": cur,
                    "pnl": pnl,
                    "pnl_pct": pnl_pct,
                }
            )

        orders = [
            {
                "id": o.id,
                "symbol": o.symbol,
                "side": o.side,
                "order_type": o.order_type,
                "qty": o.qty,
                "limit_price": float(o.limit_price) if o.limit_price is not None else None,
                "trigger_price": float(o.trigger_price) if o.trigger_price is not None else None,
                "status": o.status,
                "reject_reason": o.reject_reason,
                "fill_price": float(o.fill_price) if o.fill_price is not None else None,
                "charges": float(o.charges),
                "price_source": o.price_source,
                "sim_date": o.sim_date,
                "placed_at": o.placed_at.isoformat(),
                "journal": {
                    "reason": o.journal.reason,
                    "tags": o.journal.tags,
                }
                if hasattr(o, "journal")
                else None,
            }
            for o in self.get_user_queryset(PaperOrder).select_related("journal")[:50]
        ]

        watchlist = [
            {"symbol": w.symbol, "exchange": w.exchange}
            for w in self.get_user_queryset(PaperWatchlist)
        ]

        total_virtual_val = round(float(account.virtual_cash) + total_holdings_val, 2)
        return Response(
            {
                "account": {
                    "starting_cash": float(account.starting_cash),
                    "virtual_cash": float(account.virtual_cash),
                    "holdings_value": round(total_holdings_val, 2),
                    "total_virtual_value": total_virtual_val,
                    "sim_date": account.sim_date,
                    "scenario_name": account.scenario_name,
                    "reset_count": account.reset_count,
                },
                "positions": pos_out,
                "orders": orders,
                "watchlist": watchlist,
                "is_synthetic": is_demo_data_enabled(),
            }
        )


class PaperOrderPlaceView(UserScopedMixin, APIView):
    permission_classes = [IsAuthenticated]
    throttle_scope = "lab_order"

    def post(self, request):
        symbol = (request.data.get("symbol") or "").strip().upper()
        side = (request.data.get("side") or "").strip().upper()
        order_type = (request.data.get("order_type") or "MARKET").strip().upper()
        idempotency_key = (request.data.get("idempotency_key") or "").strip()

        if idempotency_key:
            existing = self.get_user_queryset(PaperOrder).filter(
                idempotency_key=idempotency_key
            ).first()
            if existing:
                return Response(
                    {
                        "order_id": existing.id,
                        "status": existing.status,
                        "detail": "Order already processed (idempotent).",
                    }
                )

        if side not in ("BUY", "SELL"):
            return Response({"detail": "side must be BUY or SELL."}, status=status.HTTP_400_BAD_REQUEST)
        if order_type not in ("MARKET", "LIMIT", "STOP_LOSS"):
            return Response({"detail": "Invalid order_type."}, status=status.HTTP_400_BAD_REQUEST)

        try:
            qty = int(request.data.get("qty", 0))
        except (TypeError, ValueError):
            qty = 0
        if qty <= 0:
            return Response({"detail": "Quantity must be a positive whole integer."}, status=status.HTTP_400_BAD_REQUEST)

        provider = get_price_provider("historical")
        valid_syms = {s["symbol"] for s in provider.searchSymbols("")}
        if symbol not in valid_syms:
            return Response({"detail": f"Symbol '{symbol}' not found in dataset."}, status=status.HTTP_400_BAD_REQUEST)

        limit_px = request.data.get("limit_price")
        trigger_px = request.data.get("trigger_price")
        if order_type == "LIMIT" and (limit_px is None or float(limit_px) <= 0):
            return Response({"detail": "Limit price is required for LIMIT orders."}, status=status.HTTP_400_BAD_REQUEST)
        if order_type == "STOP_LOSS" and (trigger_px is None or float(trigger_px) <= 0):
            return Response({"detail": "Trigger price is required for STOP_LOSS orders."}, status=status.HTTP_400_BAD_REQUEST)

        account = _get_or_create_paper_account(request.user)
        quote = provider.getQuote(symbol, as_of_date=account.sim_date)
        cur_px = Decimal(str(quote["price"]))

        # Non-blocking risk nudges
        nudges = []
        if side == "BUY":
            est_val = float(qty) * float(cur_px)
            if est_val > float(account.virtual_cash) * 0.5:
                nudges.append("Risk nudge: This buy uses more than 50% of your available virtual cash.")
            if est_val > float(account.starting_cash) * 0.25:
                nudges.append("Risk nudge: This position puts more than 25% of portfolio value in one symbol.")

        with transaction.atomic():
            order = PaperOrder.objects.create(
                user=request.user,
                symbol=symbol,
                exchange="NSE" if symbol == "NIFTY50" else "BSE",
                side=side,
                order_type=order_type,
                qty=qty,
                limit_price=Decimal(str(limit_px)) if limit_px else None,
                trigger_price=Decimal(str(trigger_px)) if trigger_px else None,
                status="open",
                price_source=quote["source"],
                sim_date=account.sim_date,
                idempotency_key=idempotency_key,
            )
            if order_type == "MARKET":
                order = _execute_paper_order_atomic(
                    request.user, account, order, cur_px, account.sim_date
                )

        return Response(
            {
                "order_id": order.id,
                "status": order.status,
                "reject_reason": order.reject_reason,
                "fill_price": float(order.fill_price) if order.fill_price is not None else None,
                "charges": float(order.charges),
                "nudges": nudges,
            },
            status=status.HTTP_201_CREATED if order.status != "rejected" else status.HTTP_400_BAD_REQUEST,
        )


class PaperOrderCancelView(UserScopedMixin, APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, order_id: int):
        order = self.get_user_object_or_404(PaperOrder, id=order_id)
        if order.status != "open":
            return Response({"detail": "Only open orders can be cancelled."}, status=status.HTTP_400_BAD_REQUEST)
        order.status = "cancelled"
        order.save(update_fields=["status"])
        return Response({"order_id": order.id, "status": "cancelled"})


class PaperOrderJournalView(UserScopedMixin, APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, order_id: int):
        order = self.get_user_object_or_404(PaperOrder, id=order_id)
        reason = (request.data.get("reason") or "").strip()
        tags = request.data.get("tags", [])
        if not isinstance(tags, list):
            tags = []
        journal, _ = PaperJournal.objects.update_or_create(
            user=request.user,
            order=order,
            defaults={"reason": reason, "tags": tags[:8]},
        )
        return Response({"order_id": order.id, "reason": journal.reason, "tags": journal.tags})


class PaperReplayView(UserScopedMixin, APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        action = (request.data.get("action") or "next_day").strip()
        symbol = (request.data.get("symbol") or "NIFTY50").strip().upper()
        account = _get_or_create_paper_account(request.user)

        bars = load_historical_bars(symbol)["bars"]
        dates = [b["date"] for b in bars]
        if not dates:
            return Response({"detail": "No historical dates available."}, status=status.HTTP_400_BAD_REQUEST)

        cur_idx = 0
        for i, d in enumerate(dates):
            if d <= account.sim_date:
                cur_idx = i

        if action == "next_day":
            new_idx = min(len(dates) - 1, cur_idx + 1)
        elif action == "next_week":
            new_idx = min(len(dates) - 1, cur_idx + 5)
        elif action == "jump_to_date":
            target = (request.data.get("date") or "").strip()
            eligible = [i for i, d in enumerate(dates) if d <= target]
            new_idx = eligible[-1] if eligible else 0
        elif action == "set_scenario":
            account.scenario_name = (request.data.get("scenario_name") or "Custom Replay").strip()
            new_idx = 0 if request.data.get("start_date") is None else cur_idx
            if request.data.get("start_date"):
                target = str(request.data.get("start_date"))
                eligible = [i for i, d in enumerate(dates) if d >= target]
                new_idx = eligible[0] if eligible else 0
        else:
            new_idx = cur_idx

        stepped_bars = bars[cur_idx + 1 : new_idx + 1] if new_idx > cur_idx else []
        account.sim_date = dates[new_idx]
        account.save(update_fields=["sim_date", "scenario_name", "updated_at"])

        # Evaluate open LIMIT and STOP_LOSS orders against each stepped bar's High and Low
        executed_ids = []
        open_orders = list(self.get_user_queryset(PaperOrder).filter(status="open"))
        for bar in stepped_bars:
            bar_hi = Decimal(str(bar["high"]))
            bar_lo = Decimal(str(bar["low"]))
            for o in open_orders:
                if o.status != "open":
                    continue
                if o.order_type == "LIMIT" and o.limit_price is not None:
                    if (o.side == "BUY" and bar_lo <= o.limit_price) or (
                        o.side == "SELL" and bar_hi >= o.limit_price
                    ):
                        with transaction.atomic():
                            _execute_paper_order_atomic(
                                request.user, account, o, o.limit_price, bar["date"]
                            )
                        executed_ids.append(o.id)
                elif o.order_type == "STOP_LOSS" and o.trigger_price is not None:
                    if o.side == "SELL" and bar_lo <= o.trigger_price:
                        with transaction.atomic():
                            _execute_paper_order_atomic(
                                request.user, account, o, o.trigger_price, bar["date"]
                            )
                        executed_ids.append(o.id)

        return Response(
            {
                "sim_date": account.sim_date,
                "scenario_name": account.scenario_name,
                "executed_order_ids": executed_ids,
            }
        )


class PaperResetView(UserScopedMixin, APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        starting_cash = Decimal(str(request.data.get("starting_cash") or "1000000.00"))
        if starting_cash <= 0:
            return Response({"detail": "Starting cash must be positive."}, status=status.HTTP_400_BAD_REQUEST)
        with transaction.atomic():
            account = _get_or_create_paper_account(request.user)
            PaperOrder.objects.filter(user=request.user).delete()
            PaperPosition.objects.filter(user=request.user).delete()
            account.starting_cash = starting_cash
            account.virtual_cash = starting_cash
            account.sim_date = "2026-10-01"
            account.reset_count += 1
            account.save()
        return Response({"detail": "Virtual account reset.", "reset_count": account.reset_count})


class PaperWatchlistView(UserScopedMixin, APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        symbol = (request.data.get("symbol") or "").strip().upper()
        if not symbol:
            return Response({"detail": "symbol required."}, status=status.HTTP_400_BAD_REQUEST)
        PaperWatchlist.objects.get_or_create(
            user=request.user, symbol=symbol, defaults={"exchange": "NSE" if symbol == "NIFTY50" else "BSE"}
        )
        return Response({"symbol": symbol})

    def delete(self, request):
        symbol = (request.query_params.get("symbol") or "").strip().upper()
        self.get_user_queryset(PaperWatchlist).filter(symbol=symbol).delete()
        return Response({"deleted": True})


class StrategyBacktestView(UserScopedMixin, APIView):
    permission_classes = [IsAuthenticated]
    throttle_scope = "lab_backtest"

    def post(self, request):
        template = (request.data.get("template") or "ma_crossover").strip()
        symbol = (request.data.get("symbol") or "NIFTY50").strip().upper()
        date_from = request.data.get("start_date") or None
        date_to = request.data.get("end_date") or None
        starting_capital = float(request.data.get("starting_capital") or 100000.0)
        slippage_pct = float(request.data.get("slippage_pct") or 0.0)
        include_charges = bool(request.data.get("include_charges", True))
        params = request.data.get("params") or {}
        save_run = bool(request.data.get("save_run", True))

        provider = get_price_provider("historical")
        try:
            bars = provider.getCandles(symbol, date_from=date_from, date_to=date_to)
            result = run_backtest(
                bars=bars,
                template=template,
                params=params,
                starting_capital=starting_capital,
                slippage_pct=slippage_pct,
                include_charges=include_charges,
            )
        except ValueError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        except FileNotFoundError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_404_NOT_FOUND)

        if save_run:
            StrategyRun.objects.create(
                user=request.user,
                template=template,
                symbol=symbol,
                start_date=bars[0]["date"],
                end_date=bars[-1]["date"],
                starting_capital=Decimal(str(starting_capital)),
                params_json=params,
                metrics_json=result["metrics"],
            )
            UserBadge.objects.get_or_create(
                user=request.user,
                badge_code="first_backtest",
                defaults={"title": "First Strategy Backtest"},
            )

        return Response(result)


class StrategyRunListView(UserScopedMixin, APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        runs = [
            {
                "id": r.id,
                "template": r.template,
                "symbol": r.symbol,
                "start_date": r.start_date,
                "end_date": r.end_date,
                "starting_capital": float(r.starting_capital),
                "params": r.params_json,
                "metrics": r.metrics_json,
                "created_at": r.created_at.isoformat(),
            }
            for r in self.get_user_queryset(StrategyRun)[:30]
        ]
        return Response({"runs": runs})

    def delete(self, request, run_id: int):
        run = self.get_user_object_or_404(StrategyRun, id=run_id)
        run.delete()
        return Response({"deleted": True})
