import { router, useFocusEffect } from "expo-router";
import { useCallback, useState } from "react";
import { FlatList, View } from "react-native";
import { api, localTime, STATUS } from "../../lib/api";
import { useAuth } from "../../lib/auth";
import { Button, Card, Loading, T } from "../../components/ui";

type Conv = { order_id: number; title: string; status: string; with: string; last_message: string;
  last_from: string | null; last_at: string; has_messages: boolean };

export default function Chats() {
  const { role } = useAuth();
  const [rows, setRows] = useState<Conv[] | null>(null);
  const [refreshing, setRefreshing] = useState(false);
  const load = useCallback(async () => { setRows(await api<Conv[]>("/orders/conversations")); }, []);
  useFocusEffect(useCallback(() => { load(); const t = setInterval(load, 15000); return () => clearInterval(t); }, [load]));
  if (!rows) return <Loading />;
  return (
    <FlatList contentContainerStyle={{ padding: 16 }} data={rows} keyExtractor={(r) => String(r.order_id)}
      refreshing={refreshing} onRefresh={async () => { setRefreshing(true); await load(); setRefreshing(false); }}
      ListHeaderComponent={<T muted>كل طلب له محادثة مع {role === "partner" ? "العميل" : "الورشة أو المحل"}. المحادثات تحت إشراف ترباس للجودة والسلامة.</T>}
      ListEmptyComponent={
        <View style={{ marginTop: 24 }}>
          <T muted>ما عندك محادثات للحين. تبدأ المحادثة أول ما تسوي طلب.</T>
          {role !== "partner" && <Button title="اطلب خدمة" onPress={() => router.navigate("/home")} />}
        </View>
      }
      renderItem={({ item }) => (
        <Card onPress={() => router.push({ pathname: "/chat/[id]", params: { id: item.order_id } })}>
          <View style={{ flexDirection: "row-reverse", justifyContent: "space-between" }}>
            <T bold>{item.with} · #{item.order_id}</T>
            <T muted>{item.has_messages ? localTime(item.last_at) : ""}</T>
          </View>
          <T muted>{item.title} · {STATUS[item.status] ?? item.status}</T>
          <T>{item.has_messages ? `${item.last_from === role ? "أنت: " : ""}${item.last_message}` : "ابدأ المحادثة"}</T>
        </Card>
      )} />
  );
}
