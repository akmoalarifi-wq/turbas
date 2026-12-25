import { useCallback, useEffect, useRef, useState } from "react";
import { FlatList, KeyboardAvoidingView, Platform, View } from "react-native";
import { api } from "../lib/api";
import { Button, C, Chip, ErrorText, Input, Loading, T } from "../components/ui";

type Msg = { id: number; from: "me" | "support"; body: string; at: string };
const TOPICS = ["مشكلة بطلب", "مشكلة بالدخول", "مشكلة بالدفع", "اقتراح"];

/** Technical support: one conversation with the Terbas team. */
export default function Support() {
  const [data, setData] = useState<{ welcome: string; messages: Msg[] } | null>(null);
  const [text, setText] = useState("");
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const list = useRef<FlatList<Msg>>(null);
  const load = useCallback(async () => { try { setData(await api("/support")); } catch (e: any) { setErr(e.message); } }, []);
  useEffect(() => { load(); const t = setInterval(load, 15000); return () => clearInterval(t); }, [load]);

  const send = async (body: string) => {
    setBusy(true); setErr(null);
    try { await api("/support", { body: { body } }); setText(""); await load(); }
    catch (e: any) { setErr(e.message); } finally { setBusy(false); }
  };
  if (!data) return <Loading />;
  const bubble = (m: { from: string; body: string }, key: string) => (
    <View key={key} style={{ alignSelf: m.from === "me" ? "flex-end" : "flex-start", maxWidth: "85%", marginVertical: 3,
      backgroundColor: m.from === "me" ? C.brand : "#fff", borderRadius: 14, paddingVertical: 8, paddingHorizontal: 12,
      borderWidth: m.from === "me" ? 0 : 1, borderColor: C.border }}>
      <T style={{ color: m.from === "me" ? "#fff" : C.text }}>{m.body}</T>
    </View>
  );
  return (
    <KeyboardAvoidingView style={{ flex: 1, backgroundColor: C.bg }} behavior={Platform.OS === "ios" ? "padding" : undefined} keyboardVerticalOffset={90}>
      <FlatList ref={list} data={data.messages} keyExtractor={(m) => String(m.id)} contentContainerStyle={{ padding: 12 }}
        onContentSizeChange={() => list.current?.scrollToEnd({ animated: false })}
        ListHeaderComponent={bubble({ from: "support", body: data.welcome }, "w")}
        renderItem={({ item }) => bubble(item, String(item.id))} />
      <ErrorText msg={err} />
      <View style={{ backgroundColor: "#fff", borderTopWidth: 1, borderColor: C.border, padding: 8 }}>
        {data.messages.length === 0 && (
          <View style={{ flexDirection: "row-reverse", flexWrap: "wrap" }}>
            {TOPICS.map((t) => <Chip key={t} label={t} onPress={() => setText(t + ": ")} />)}
          </View>
        )}
        <View style={{ flexDirection: "row-reverse", alignItems: "center" }}>
          <Input style={{ flex: 1 }} placeholder="اكتب مشكلتك أو سؤالك" value={text} onChangeText={setText} maxLength={2000} multiline />
          <Button title="إرسال" busy={busy} disabled={!text.trim()} onPress={() => send(text)} />
        </View>
      </View>
    </KeyboardAvoidingView>
  );
}
