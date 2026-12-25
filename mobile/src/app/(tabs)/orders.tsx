import { router, useFocusEffect } from "expo-router";
import { useCallback, useState } from "react";
import { FlatList } from "react-native";
import { api, localDate, sar, STATUS } from "../../lib/api";
import { Card, Loading, Screen, T } from "../../components/ui";

type Row = { id: number; title: string; status: string; total: number; created_at: string };

export default function Orders() {
  const [rows, setRows] = useState<Row[] | null>(null);
  useFocusEffect(useCallback(() => { api<Row[]>("/orders").then(setRows); }, []));
  if (!rows) return <Loading />;
  return (
    <FlatList contentContainerStyle={{ padding: 16 }} data={rows} keyExtractor={(r) => String(r.id)}
      ListEmptyComponent={<T muted>ما عندك طلبات للحين</T>}
      renderItem={({ item }) => (
        <Card onPress={() => router.push({ pathname: "/order/[id]", params: { id: item.id } })}>
          <T bold>{item.title}</T>
          <T muted>{STATUS[item.status] ?? item.status} · {sar(item.total)} · {localDate(item.created_at)}</T>
        </Card>
      )} />
  );
}
