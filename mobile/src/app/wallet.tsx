import { useCallback, useEffect, useState } from "react";
import { useFocusEffect } from "expo-router";
import { ScrollView, Text, View } from "react-native";
import { api, sar } from "../lib/api";
import { useAuth } from "../lib/auth";
import { Button, C, Card, Chip, ErrorText, Input, Loading, T } from "../components/ui";

type Wallet = { balance: number; cash: number; gift: number; withdrawable: number; owner: string; pending_withdrawal: { id: number; amount: number } | null; bonus: { base: number; transfer: number; min: number }; note: string;
  entries: { amount: number; kind: string; bucket: string; note: string; at: string }[]; pending_topups: { id: number; amount: number; method: string }[] };
const KIND: Record<string, string> = { topup: "شحن", bonus: "🎁 هدية ترباس", spend: "طلب", refund: "إرجاع", payment: "سداد",
  withdraw: "سحب", forfeit: "🎁 هدية المبلغ المسحوب", clawback: "خصم هدية" };

/** المحفظة: prepaid credit with a bonus, for companies and individuals. */
export default function WalletScreen() {
  const { me, refresh } = useAuth();
  const [w, setW] = useState<Wallet | null>(null);
  const [amount, setAmount] = useState("");
  const [method, setMethod] = useState<"transfer" | "sadad">("transfer");
  const [msg, setMsg] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [out, setOut] = useState("");
  const [sure, setSure] = useState(false);
  type Quote = { ok: boolean; gift_lost: number; clawback: number; gift_left: number };
  const [quote, setQuote] = useState<Quote | null>(null);
  useEffect(() => {  // what this amount would take off the gift, shown before they ask
    const v = Number(out);
    if (!(v > 0)) { setQuote(null); return; }
    const t = setTimeout(() => api<Quote>("/me/wallet/withdraw-quote", { query: { amount: v } }).then(setQuote).catch(() => setQuote(null)), 300);
    return () => clearTimeout(t);
  }, [out]);
  const load = async () => setW(await api<Wallet>("/me/wallet"));
  useFocusEffect(useCallback(() => { load(); }, []));
  if (!w) return <Loading />;
  const canTopup = w.owner === "user" || me?.company?.role === "manager";
  const n = Number(amount) || 0;
  const rate = n >= w.bonus.min ? w.bonus.transfer : w.bonus.base;
  const pct = (x: number) => `${Math.round(x * 100)}%`;
  return (
    <ScrollView contentContainerStyle={{ padding: 16 }}>
      <Card>
        <T muted>{w.owner === "company" ? `رصيد ${me?.company?.name ?? "الشركة"}` : "رصيدك"}</T>
        <Text style={{ fontSize: 28, fontWeight: "700", textAlign: "right", color: w.balance < 0 ? C.danger : C.text }}>{sar(w.balance)}</Text>
        {w.balance < 0 && <T muted>هذا المستحق على الشركة لين السداد آخر الشهر.</T>}
        <View style={{ flexDirection: "row-reverse", marginTop: 8 }}>
          <View style={{ flex: 1, padding: 10, borderRadius: 10, backgroundColor: C.border, marginLeft: 6 }}>
            <T muted>💵 الكاش</T><T bold>{sar(w.cash)}</T><T muted>تقدر تسحبه</T>
          </View>
          <View style={{ flex: 1, padding: 10, borderRadius: 10, backgroundColor: C.border }}>
            <T muted>🎁 هدية ترباس</T><T bold>{sar(w.gift)}</T><T muted>للطلبات بس</T>
          </View>
        </View>
        <T muted>{w.note}</T>
      </Card>
      {canTopup && (
        <Card>
          <T bold>اشحن وخذ هدية</T>
          <T muted>بالتحويل أو سداد: هدية {pct(w.bonus.transfer)} من {sar(w.bonus.min)} وفوق، وأقل من كذا {pct(w.bonus.base)}.</T>
          <View style={{ flexDirection: "row-reverse", flexWrap: "wrap" }}>
            <Chip label="تحويل بنكي" on={method === "transfer"} onPress={() => setMethod("transfer")} />
            <Chip label="فاتورة سداد" on={method === "sadad"} onPress={() => setMethod("sadad")} />
            {["مدى", "Apple Pay", "STC Pay"].map((x) => <Chip key={x} label={`${x} (قريباً)`} onPress={() => {}} />)}
          </View>
          <View style={{ flexDirection: "row-reverse", flexWrap: "wrap" }}>
            {[500, 1000, 5000, 20000].map((v) => <Chip key={v} label={sar(v)} on={n === v} onPress={() => setAmount(String(v))} />)}
          </View>
          <Input placeholder="أو اكتب المبلغ" keyboardType="number-pad" value={amount} onChangeText={(v) => setAmount(v.replace(/\D/g, ""))} />
          {n >= 50 && <T>ينضاف لك {sar(n + n * rate)} ({sar(n * rate)} منها هدية من ترباس)</T>}
          <ErrorText msg={err} />
          {!!msg && <T bold>{msg}</T>}
          <Button title="اطلب الشحن" disabled={n < 50} onPress={async () => {
            setErr(null); setMsg(null);
            try {
              const r = await api<{ how: string }>("/me/wallet/topup-request", { body: { amount: n, method } });
              setMsg(r.how); setAmount(""); await load(); await refresh();
            } catch (e: any) { setErr(e.message); }
          }} />
        </Card>
      )}
      {w.pending_topups.map((t) => <T key={t.id} muted>شحن {sar(t.amount)} ينتظر التأكيد</T>)}
      {canTopup && (w.pending_withdrawal ? <T muted>طلب سحب {sar(w.pending_withdrawal.amount)} قيد المراجعة</T> : w.withdrawable > 0 && (
        <Card>
          <T bold>سحب الكاش</T>
          {w.withdrawable < w.cash && <T muted>تقدر تسحب {sar(w.withdrawable)}، لأنك صرفت من الهدية أكثر من نصيب الكاش اللي صرفته، فينخصم الفرق.</T>}
          <Input placeholder={`المبلغ (لين ${sar(w.withdrawable)})`} keyboardType="number-pad" value={out} onChangeText={(v) => { setOut(v.replace(/\D/g, "")); setSure(false); }} />
          {w.gift > 0 && !quote && <T muted>لو سحبت، تنشال هدية المبلغ اللي تسحبه بس. هدية الفلوس اللي صرفتها تبقى لك للطلبات.</T>}
          {!!quote && (quote.gift_lost > 0 || quote.clawback > 0) && (
            <T>لو سحبت {sar(Number(out))}: تنشال {sar(quote.gift_lost)} من الهدية{quote.clawback > 0 ? `، وينخصم ${sar(quote.clawback)} مقابل هدية صرفتها فوق نصيبك` : ""}، ويبقى لك {sar(quote.gift_left)} هدية للطلبات.</T>
          )}
          <Button kind={sure ? "primary" : "ghost"} title={sure ? "أكيد، اطلب السحب" : "اطلب السحب"}
            disabled={!(Number(out) > 0 && Number(out) <= w.withdrawable)} onPress={async () => {
              if ((quote?.gift_lost ?? 0) + (quote?.clawback ?? 0) > 0 && !sure) { setSure(true); return; }
              setErr(null);
              try { const r = await api<{ how: string }>("/me/wallet/withdraw-request", { body: { amount: Number(out) } }); setMsg(r.how); setOut(""); setSure(false); await load(); }
              catch (e: any) { setErr(e.message); }
            }} />
        </Card>
      ))}
      <T bold>الحركات</T>
      {w.entries.map((e, i) => (
        <View key={i} style={{ flexDirection: "row-reverse", justifyContent: "space-between", paddingVertical: 6, borderBottomWidth: 1, borderColor: C.border }}>
          <T>{KIND[e.kind] ?? e.kind}{e.kind === "spend" && e.bucket === "gift" ? " (من الهدية)" : ""}{e.note && e.kind !== "bonus" ? ` · ${e.note}` : ""}</T>
          <Text style={{ color: e.amount < 0 ? C.danger : C.ok }}>{e.amount > 0 ? "+" : ""}{e.amount.toFixed(2)}</Text>
        </View>
      ))}
      {w.entries.length === 0 && <T muted>ما فيه حركات للحين.</T>}
    </ScrollView>
  );
}
