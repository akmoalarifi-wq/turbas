import { router, useLocalSearchParams, useNavigation } from "expo-router";
import { useCallback, useEffect, useRef, useState } from "react";
import { FlatList, KeyboardAvoidingView, Platform, View } from "react-native";
import { api, localTime, STATUS } from "../../lib/api";
import { useAuth } from "../../lib/auth";
import { Button, C, Chip, ErrorText, Input, Loading, T } from "../../components/ui";

type Msg = { id: number; from: string; body: string; at: string };
type Order = { id: number; title: string; status: string; provider_code?: string; customer_name?: string };

const QUICK_CUSTOMER = ["متى أجيب السيارة؟", "كم تاخذ وقت؟", "وصلت الورشة", "السعر يشمل القطع؟"];
const QUICK_PARTNER = ["حياك بكرة الصبح", "السيارة جاهزة", "نحتاج قطعة زيادة، بنرسل لك إضافة بالطلب", "وش الأعراض بالضبط؟"];

export default function Chat() {
  const { id } = useLocalSearchParams<{ id: string }>();
  const { role } = useAuth();
  const nav = useNavigation();
  const [o, setO] = useState<Order | null>(null);
  const [msgs, setMsgs] = useState<Msg[]>([]);
  const [text, setText] = useState("");
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const list = useRef<FlatList<Msg>>(null);

  const load = useCallback(async () => {
    try {
      const order = await api<Order>(`/orders/${id}`);
      setO(order);
      nav.setOptions({ title: role === "partner" ? `${order.customer_name} · #${order.id}` : `${order.provider_code} · #${order.id}` });
      setMsgs(await api<Msg[]>(`/orders/${id}/messages`));
    } catch (e: any) { setErr(e.message); }
  }, [id]);
  useEffect(() => { load(); const t = setInterval(load, 5000); return () => clearInterval(t); }, [load]);

  const send = async (body: string) => {
    if (!body.trim()) return;
    setBusy(true); setErr(null);
    try { await api(`/orders/${id}/messages`, { body: { body } }); setText(""); await load(); }
    catch (e: any) { setErr(e.message); } finally { setBusy(false); }
  };

  if (!o) return <Loading />;
  const closed = o.status === "cancelled";
  return (
    <KeyboardAvoidingView style={{ flex: 1, backgroundColor: C.bg }} behavior={Platform.OS === "ios" ? "padding" : undefined} keyboardVerticalOffset={90}>
      <View style={{ padding: 12, borderBottomWidth: 1, borderColor: C.border, backgroundColor: "#fff" }}>
        <T bold>{o.title}</T>
        <View style={{ flexDirection: "row-reverse", justifyContent: "space-between", alignItems: "center" }}>
          <T muted>{STATUS[o.status] ?? o.status}</T>
          <Chip label="تفاصيل الطلب" onPress={() => router.push({ pathname: "/order/[id]", params: { id: o.id } })} />
        </View>
      </View>
      <FlatList ref={list} data={msgs} keyExtractor={(m) => String(m.id)} contentContainerStyle={{ padding: 12 }}
        onContentSizeChange={() => list.current?.scrollToEnd({ animated: false })}
        ListHeaderComponent={<T muted style={{ textAlign: "center" }}>المحادثة تحت إشراف ترباس للجودة والسلامة، وأرقام الجوال والروابط تنخفي تلقائيًا.</T>}
        ListEmptyComponent={<T muted style={{ textAlign: "center", marginTop: 16 }}>ما فيه رسائل للحين، اكتب أول رسالة.</T>}
        renderItem={({ item: m }) => {
          const mine = m.from === role;
          return (
            <View style={{ alignSelf: mine ? "flex-end" : "flex-start", maxWidth: "80%", marginVertical: 3,
              backgroundColor: mine ? C.brand : "#fff", borderRadius: 14, paddingVertical: 8, paddingHorizontal: 12,
              borderWidth: mine ? 0 : 1, borderColor: C.border }}>
              <T style={{ color: mine ? "#fff" : C.text }}>{m.body}</T>
              <T muted style={{ fontSize: 11, color: mine ? "#D6E6F2" : C.muted }}>{localTime(m.at)}</T>
            </View>
          );
        }} />
      <ErrorText msg={err} />
      {closed ? <T muted style={{ textAlign: "center", padding: 12 }}>الطلب ملغي، والمحادثة مقفلة.</T> : (
        <View style={{ backgroundColor: "#fff", borderTopWidth: 1, borderColor: C.border, padding: 8 }}>
          {msgs.length < 2 && (
            <View style={{ flexDirection: "row-reverse", flexWrap: "wrap" }}>
              {(role === "partner" ? QUICK_PARTNER : QUICK_CUSTOMER).map((q) => <Chip key={q} label={q} onPress={() => send(q)} />)}
            </View>
          )}
          <View style={{ flexDirection: "row-reverse", alignItems: "center" }}>
            <Input style={{ flex: 1 }} placeholder="اكتب رسالة" value={text} onChangeText={setText} maxLength={1000} multiline />
            <Button title="إرسال" busy={busy} disabled={!text.trim()} onPress={() => send(text)} />
          </View>
        </View>
      )}
    </KeyboardAvoidingView>
  );
}
