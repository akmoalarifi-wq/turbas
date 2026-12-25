import { router, useLocalSearchParams } from "expo-router";
import { useCallback, useEffect, useState } from "react";
import { Linking, ScrollView, View } from "react-native";
import { api, sar, STATUS } from "../../lib/api";
import { useAuth } from "../../lib/auth";
import { Button, C, Card, Chip, ErrorText, Input, Loading, Screen, T } from "../../components/ui";

type Order = { id: number; title: string; status: string; payment_status: string; total: number; car: string;
  provider_code: string; provider_map_url?: string; warranty_days: number; can_review: boolean;
  can_review_warranty: boolean; points_discount: number; payment_method: string;
  customer_name?: string; commission?: number; loyalty?: number; no_show?: boolean;
  cancel_request?: { status: string; reason: string; note: string } | null; cancel_reason?: string; points_payout_from_terbas?: number; delivery_address?: string;
  addons: Addon[]; note?: string };
type Addon = { id: number; kind: "labor" | "parts"; title: string; price: number; reason: string; status: string };
const ADDON_STATUS: Record<string, string> = { pending: "تنتظر موافقتك", accepted: "موافق عليها", rejected: "مرفوضة" };

function Rate({ label, v, set }: { label: string; v: number; set: (n: number) => void }) {
  return (
    <View style={{ flexDirection: "row-reverse", alignItems: "center", flexWrap: "wrap" }}>
      <T>{label}: </T>
      {[1, 2, 3, 4, 5].map((n) => <Chip key={n} label={"★".repeat(n)} on={v === n} onPress={() => set(n)} />)}
    </View>
  );
}

export default function OrderScreen() {
  const { id } = useLocalSearchParams<{ id: string }>();
  const { role } = useAuth();
  const isPartner = role === "partner";
  const [o, setO] = useState<Order | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [r, setR] = useState({ dealing: 0, quality: 0, timeliness: 0 });
  const [reporting, setReporting] = useState(false);
  const [reason, setReason] = useState("");
  const [reported, setReported] = useState(false);
  const [adding, setAdding] = useState(false);
  const [noShowAsk, setNoShowAsk] = useState(false);
  const [cancelAsk, setCancelAsk] = useState(false);
  const [cancelWhy, setCancelWhy] = useState("");
  const [addon, setAddon] = useState({ kind: "parts", title: "", price: "", reason: "" });

  const load = useCallback(async () => {
    try {
      setO(await api<Order>(`/orders/${id}`));
    } catch (e: any) { setErr(e.message); }
  }, [id]);
  useEffect(() => { load(); const t = setInterval(load, 10000); return () => clearInterval(t); }, [load]);

  const act = async (fn: () => Promise<unknown>) => {
    setErr(null);
    try { await fn(); await load(); } catch (e: any) { setErr(e.message); }
  };

  if (!o) return <Loading />;
  return (
    <Screen>
      <ScrollView>
      <Card>
        <T bold>{o.title}</T>
        <T>{STATUS[o.status] ?? o.status} · {sar(o.total)}{o.points_discount ? " (بالنقاط)" : ""}</T>
        <T muted>{o.car}{isPartner ? ` · العميل ${o.customer_name}` : ` · مقدم الخدمة ${o.provider_code}`}</T>
        {!!o.note && <T>{isPartner ? "ملاحظة العميل" : "ملاحظتك"}: {o.note}</T>}
        {isPartner && <T muted>العمولة {sar(o.commission ?? 0)}{o.loyalty ? ` · نقاط الولاء ${sar(o.loyalty)}` : ""}{o.points_payout_from_terbas ? ` · ترباس يدفع لك ${sar(o.points_payout_from_terbas)} عن النقاط` : ""} · الدفع {o.payment_status === "paid" ? "مستلم" : "غير مستلم"}</T>}
        {isPartner && o.status === "pending_confirm" && <Button title="قبول الطلب" onPress={() => act(() => api(`/orders/${id}/confirm`, { body: {} }))} />}
        {isPartner && o.status === "confirmed" && <Button title="بدأ الشغل" onPress={() => act(() => api(`/orders/${id}/start`, { method: "POST" }))} />}
        {isPartner && ["confirmed", "in_progress"].includes(o.status) && <Button title="تم التسليم" onPress={() => act(() => api(`/orders/${id}/deliver`, { method: "POST" }))} />}
        {isPartner && o.payment_method === "cash" && o.payment_status === "unpaid" && o.status !== "cancelled" &&
          <Button kind="ghost" title="استلمت المبلغ كاش" onPress={() => act(() => api(`/orders/${id}/cash-received`, { method: "POST" }))} />}
        {!!o.delivery_address && <T muted>التوصيل إلى: {o.delivery_address}</T>}
        {!!o.provider_map_url && <Button kind="ghost" title="الموقع على الخريطة" onPress={() => Linking.openURL(o.provider_map_url!)} />}
        {o.status === "cancelled" && !!o.cancel_reason && <T muted>سبب الإلغاء: {o.cancel_reason}</T>}
        {!isPartner && ["pending_confirm", "confirmed"].includes(o.status) &&
          <Button kind="ghost" title="إلغاء الطلب" onPress={() => act(() => api(`/orders/${id}/cancel`, { body: {} }))} />}
        {isPartner && o.status === "confirmed" && !noShowAsk &&
          <Button kind="ghost" title="العميل ما حضر" onPress={() => setNoShowAsk(true)} />}
        {isPartner && noShowAsk && (
          <View>
            <T>متأكد إن العميل ما حضر؟ ينلغي الطلب وتنحسب على العميل.</T>
            <View style={{ flexDirection: "row-reverse" }}>
              <Button kind="danger" title="أيوه ما حضر" onPress={() => act(async () => { await api(`/orders/${id}/no-show`, { method: "POST" }); setNoShowAsk(false); })} />
              <Button kind="ghost" title="لا" onPress={() => setNoShowAsk(false)} />
            </View>
          </View>
        )}
        {isPartner && o.cancel_request && (
          <T muted>طلب الإلغاء: {{ pending: "ينتظر مراجعة ترباس", approved: "وافقت ترباس", rejected: "رفضته ترباس، كمّل الشغل" }[o.cancel_request.status]}
            {o.cancel_request.note ? ` · ${o.cancel_request.note}` : ""}</T>
        )}
        {isPartner && ["confirmed", "in_progress"].includes(o.status) && o.cancel_request?.status !== "pending" && (cancelAsk ? (
          <View>
            <T>بعد القبول ما تقدر تلغي بنفسك. اكتب السبب وفريق ترباس يراجعه، والإلغاء ينزل التزامك.</T>
            <Input placeholder="ليش تبي تلغي؟" value={cancelWhy} onChangeText={setCancelWhy} maxLength={500} />
            <Button kind="danger" title="أرسل طلب الإلغاء" disabled={cancelWhy.trim().length < 5}
              onPress={() => act(async () => { await api(`/orders/${id}/cancel-request`, { body: { reason: cancelWhy } }); setCancelAsk(false); })} />
            <Button kind="ghost" title="رجوع" onPress={() => setCancelAsk(false)} />
          </View>
        ) : <Button kind="ghost" title="طلب إلغاء" onPress={() => setCancelAsk(true)} />)}
      </Card>
      {(o.addons.length > 0 || (isPartner && ["confirmed", "in_progress"].includes(o.status) && o.payment_status === "unpaid")) && (
        <Card>
          <T bold>إضافات على الطلب</T>
          {o.addons.map((a) => (
            <View key={a.id} style={{ marginVertical: 4 }}>
              <T>{a.kind === "parts" ? "قطعة" : "شغل"}: {a.title} · {sar(a.price)}</T>
              {!!a.reason && <T muted>{a.reason}</T>}
              <T muted>{isPartner && a.status === "pending" ? "تنتظر موافقة العميل" : ADDON_STATUS[a.status]}</T>
              {!isPartner && a.status === "pending" && (
                <View style={{ flexDirection: "row-reverse" }}>
                  <Button title="موافق" onPress={() => act(() => api(`/orders/${id}/addons/${a.id}/accept`, { method: "POST" }))} />
                  <Button kind="ghost" title="رفض" onPress={() => act(() => api(`/orders/${id}/addons/${a.id}/reject`, { method: "POST" }))} />
                </View>
              )}
            </View>
          ))}
          {isPartner && ["confirmed", "in_progress"].includes(o.status) && o.payment_status === "unpaid" && (adding ? (
            <View>
              <View style={{ flexDirection: "row" }}>
                <Chip label="قطعة" on={addon.kind === "parts"} onPress={() => setAddon({ ...addon, kind: "parts" })} />
                <Chip label="شغل" on={addon.kind === "labor"} onPress={() => setAddon({ ...addon, kind: "labor" })} />
              </View>
              <Input placeholder="وش الإضافة؟" value={addon.title} onChangeText={(v) => setAddon({ ...addon, title: v })} maxLength={120} />
              <Input placeholder="السعر (ريال)" keyboardType="decimal-pad" value={addon.price} onChangeText={(v) => setAddon({ ...addon, price: v })} />
              <Input placeholder="ليش تحتاجها؟" value={addon.reason} onChangeText={(v) => setAddon({ ...addon, reason: v })} maxLength={500} />
              <Button title="أرسلها للعميل" disabled={addon.title.trim().length < 2 || !(Number(addon.price) > 0)}
                onPress={() => act(async () => {
                  await api(`/orders/${id}/addons`, { body: { ...addon, price: Number(addon.price) } });
                  setAdding(false); setAddon({ kind: "parts", title: "", price: "", reason: "" });
                })} />
            </View>
          ) : <Button kind="ghost" title="أضف قطعة أو شغل زيادة" onPress={() => setAdding(true)} />)}
        </Card>
      )}
      {!isPartner && o.can_review && (
        <Card>
          <T bold>قيّم الخدمة</T>
          <Rate label="التعامل" v={r.dealing} set={(n) => setR({ ...r, dealing: n })} />
          <Rate label="جودة الشغل" v={r.quality} set={(n) => setR({ ...r, quality: n })} />
          <Rate label="الالتزام بالمدة" v={r.timeliness} set={(n) => setR({ ...r, timeliness: n })} />
          <Button title="أرسل التقييم" disabled={!r.dealing || !r.quality || !r.timeliness}
            onPress={() => act(() => api(`/orders/${id}/review`, { body: r }))} />
        </Card>
      )}
      {!isPartner && o.can_review_warranty && (
        <Card>
          <T bold>خلصت مدة الضمان. احتجت الورشة خلالها؟</T>
          <Button kind="ghost" title="ما احتجت" onPress={() => act(() => api(`/orders/${id}/warranty-review`, { body: { needed_warranty: false } }))} />
          <Button kind="ghost" title="احتجت والتزموا" onPress={() => act(() => api(`/orders/${id}/warranty-review`, { body: { needed_warranty: true, honored: true } }))} />
          <Button kind="danger" title="احتجت وماطلوا" onPress={() => act(() => api(`/orders/${id}/warranty-review`, { body: { needed_warranty: true, honored: false } }))} />
        </Card>
      )}
      <Button title={isPartner ? "💬 المحادثة مع العميل" : "💬 المحادثة مع الورشة"}
        onPress={() => router.push({ pathname: "/chat/[id]", params: { id: o.id } })} />
      <ErrorText msg={err} />
      {reported ? <T muted>وصلنا بلاغك، بنراجعه.</T> : reporting ? (
        <View>
          <Input placeholder="وش صار؟" value={reason} onChangeText={setReason} maxLength={500} />
          <Button kind="danger" title="أرسل البلاغ" disabled={reason.trim().length < 3} onPress={() => act(async () => {
            await api(`/orders/${id}/report`, { body: { reason } }); setReporting(false); setReported(true);
          })} />
        </View>
      ) : <Button kind="ghost" title="بلّغ عن إساءة" onPress={() => setReporting(true)} />}
      </ScrollView>
    </Screen>
  );
}
