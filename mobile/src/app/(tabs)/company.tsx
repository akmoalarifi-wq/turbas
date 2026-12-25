import { router, useFocusEffect } from "expo-router";
import { useCallback, useState } from "react";
import { ScrollView, Text, View } from "react-native";
import { api, sar } from "../../lib/api";
import { Button, C, Card, Chip, ErrorText, Input, Loading, T, Title } from "../../components/ui";
import { useAuth } from "../../lib/auth";
import { MaintenanceView, type Summary } from "../maintenance";
import { confirmThen } from "./account";

type Dash = {
  company: { name: string; billing: string; approval_limit: number; monthly_budget: number; annual_budget: number; credit_limit: number };
  me: { role: string }; spend: { month: number; year: number }; wallet: number; maintenance: Summary;
  pending_approvals: { order_id: number; title: string; total: number; car: string; by: string }[];
  members: { id: number; name: string; phone: string; role: string }[];
  invites?: { id: number; phone: string }[];
};

function Budget({ label, used, budget }: { label: string; used: number; budget: number }) {
  const pct = budget ? Math.min(100, (100 * used) / budget) : 0;
  return (
    <View style={{ marginVertical: 4 }}>
      <View style={{ flexDirection: "row-reverse", justifyContent: "space-between" }}>
        <T>{label}</T><T>{sar(used)}{budget ? ` من ${sar(budget)}` : ""}</T>
      </View>
      {!!budget && (
        <View style={{ height: 8, backgroundColor: C.border, borderRadius: 4, overflow: "hidden", flexDirection: "row-reverse" }}>
          <View style={{ width: `${pct}%`, backgroundColor: pct > 90 ? C.danger : C.brand }} />
        </View>
      )}
    </View>
  );
}

/** ترباس للشركات: the fleet dashboard. */
export default function Company() {
  const [d, setD] = useState<Dash | null>(null);
  const { refresh } = useAuth();
  const [err, setErr] = useState<string | null>(null);
  const [msg, setMsg] = useState<string | null>(null);
  const [edit, setEdit] = useState(false);
  const [form, setForm] = useState({ approval_limit: "", monthly_budget: "", annual_budget: "" });
  const [member, setMember] = useState({ phone: "", name: "" });
  const load = async () => { try { setD(await api<Dash>("/company")); } catch (e: any) { setErr(e.message); } };
  useFocusEffect(useCallback(() => { load(); }, []));
  const act = async (fn: () => Promise<unknown>) => { setErr(null); try { await fn(); await load(); } catch (e: any) { setErr(e.message); } };
  if (!d) return err ? <View style={{ padding: 16 }}><ErrorText msg={err} /></View> : <Loading />;
  const manager = d.me.role === "manager";
  return (
    <ScrollView contentContainerStyle={{ padding: 16 }}>
      <Title>{d.company.name}</Title>
      <Card>
        <View style={{ flexDirection: "row-reverse", justifyContent: "space-between", alignItems: "center" }}>
          <View>
            <T muted>{d.company.billing === "monthly" ? "الحساب (الدفع آخر الشهر)" : "رصيد المحفظة"}</T>
            <Text style={{ fontSize: 24, fontWeight: "700", textAlign: "right", color: d.wallet < 0 ? C.danger : C.text }}>{sar(d.wallet)}</Text>
          </View>
          <Chip label="المحفظة" onPress={() => router.push("/wallet")} />
        </View>
        <Budget label="صرف هالشهر" used={d.spend.month} budget={d.company.monthly_budget} />
        <Budget label="صرف هالسنة" used={d.spend.year} budget={d.company.annual_budget} />
        <T muted>الطلبات فوق {sar(d.company.approval_limit)} تحتاج موافقة المسؤول</T>
      </Card>
      <ErrorText msg={err} />
      {d.pending_approvals.length > 0 && <T bold>تنتظر موافقتك ({d.pending_approvals.length})</T>}
      {d.pending_approvals.map((a) => (
        <Card key={a.order_id}>
          <T bold>{a.title} · {sar(a.total)}</T>
          <T muted>{a.car} · طلبه {a.by}</T>
          {manager && (
            <View style={{ flexDirection: "row-reverse" }}>
              <Button title="موافق" onPress={() => act(() => api(`/orders/${a.order_id}/approval/approve`, { method: "POST" }))} />
              <Button kind="ghost" title="رفض" onPress={() => act(() => api(`/orders/${a.order_id}/approval/reject`, { method: "POST" }))} />
            </View>
          )}
        </Card>
      ))}
      {manager && (edit ? (
        <Card>
          <T bold>إعدادات الشركة</T>
          <Input placeholder={`حد الموافقة (الحين ${d.company.approval_limit})`} keyboardType="number-pad" value={form.approval_limit}
            onChangeText={(v) => setForm({ ...form, approval_limit: v })} />
          <Input placeholder={`ميزانية الشهر (الحين ${d.company.monthly_budget || "بدون"})`} keyboardType="number-pad" value={form.monthly_budget}
            onChangeText={(v) => setForm({ ...form, monthly_budget: v })} />
          <Input placeholder={`ميزانية السنة (الحين ${d.company.annual_budget || "بدون"})`} keyboardType="number-pad" value={form.annual_budget}
            onChangeText={(v) => setForm({ ...form, annual_budget: v })} />
          <Button title="حفظ" onPress={() => act(async () => {
            const body = Object.fromEntries(Object.entries(form).filter(([, v]) => v !== "").map(([k, v]) => [k, Number(v)]));
            await api("/company", { method: "PATCH", body }); setEdit(false);
          })} />
        </Card>
      ) : <Button kind="ghost" title="الميزانية وحد الموافقة" onPress={() => setEdit(true)} />)}
      <MaintenanceView m={d.maintenance} />
      <T bold>الموظفين</T>
      {d.members.map((m) => (
        <View key={m.id} style={{ flexDirection: "row-reverse", justifyContent: "space-between", paddingVertical: 6 }}>
          <T>{m.name || m.phone} {m.role === "manager" ? "· مسؤول" : ""}</T>
          {manager && m.role !== "manager" &&
            <Text style={{ color: C.danger }} onPress={() => act(() => api(`/company/members/${m.id}`, { method: "DELETE" }))}>إزالة</Text>}
        </View>
      ))}
      {(d.invites ?? []).map((m) => (
        <View key={m.id} style={{ flexDirection: "row-reverse", justifyContent: "space-between", paddingVertical: 6 }}>
          <T muted>{m.phone} · تنتظر موافقته</T>
          <Text style={{ color: C.danger }} onPress={() => act(() => api(`/company/members/${m.id}`, { method: "DELETE" }))}>إلغاء الدعوة</Text>
        </View>
      ))}
      {manager && (
        <Card>
          <T bold>أضف موظف أو سواق</T>
          <Input placeholder="رقم الجوال" keyboardType="phone-pad" value={member.phone} onChangeText={(v) => setMember({ ...member, phone: v })} />
          <Input placeholder="الاسم" value={member.name} onChangeText={(v) => setMember({ ...member, name: v })} />
          <T muted>يدخل برقمه ويشوف سيارات الشركة ويطلب لها. لو عنده حساب بترباس من قبل، توصله دعوة ويوافق عليها من الرئيسية.</T>
          {!!msg && <T bold>{msg}</T>}
          <Button title="أضف" disabled={member.phone.length < 9} onPress={() => act(async () => {
            const r = await api<{ invited?: boolean }>("/company/members", { body: member }); setMember({ phone: "", name: "" });
            setMsg(r.invited ? "أرسلنا له دعوة، وينضم أول ما يوافق." : "انضاف، ويقدر يدخل برقمه.");
          })} />
        </Card>
      )}
      <Button kind="ghost" title="اطلع من الشركة" onPress={() => confirmThen("الخروج من الشركة", "ترجع لحسابك الشخصي بسياراتك ومحفظتك. متأكد؟", "اطلع", async () => {
        setErr(null);
        try { await api("/me/company/leave", { method: "POST" }); await refresh(); router.replace("/"); } catch (e: any) { setErr(e.message); }
      })} />
    </ScrollView>
  );
}
