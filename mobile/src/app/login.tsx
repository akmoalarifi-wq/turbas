import { router } from "expo-router";
import { useState } from "react";
import { api, type Role } from "../lib/api";
import { useAuth } from "../lib/auth";
import { View } from "react-native";
import { Button, Chip, ErrorText, Input, Screen, T, Title } from "../components/ui";

export default function Login() {
  const { signIn } = useAuth();
  const [phone, setPhone] = useState("");
  const [name, setName] = useState("");
  const [code, setCode] = useState("");
  const [step, setStep] = useState<"phone" | "code">("phone");
  const [role, setRole] = useState<Role>("customer");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);

  const send = async () => {
    setBusy(true); setErr(null);
    try {
      await api("/auth/otp/request", { body: { phone, role } });
      setStep("code");
    } catch (e: any) { setErr(e.message); } finally { setBusy(false); }
  };
  const verify = async () => {
    setBusy(true); setErr(null);
    try {
      const r = await api<{ token: string }>("/auth/otp/verify", { body: { phone, code, name, role } });
      await signIn(r.token, role);
      router.replace("/");
    } catch (e: any) { setErr(e.message); } finally { setBusy(false); }
  };

  return (
    <Screen>
      <Title>أهلاً بك في ترباس</Title>
      {step === "phone" ? (
        <>
          <View style={{ flexDirection: "row", justifyContent: "center", marginBottom: 6 }}>
            <Chip label="عميل" on={role === "customer"} onPress={() => setRole("customer")} />
            <Chip label="ورشة أو محل" on={role === "partner"} onPress={() => setRole("partner")} />
          </View>
          <T muted>نرسل لك رمز تحقق على جوالك</T>
          <Input placeholder="رقم الجوال 05XXXXXXXX" keyboardType="phone-pad" value={phone} onChangeText={setPhone}
            textContentType="telephoneNumber" maxLength={14} />
          {role === "customer" && <Input placeholder="اسمك (اختياري)" value={name} onChangeText={setName} maxLength={80} />}
          <ErrorText msg={err} />
          <Button title="أرسل الرمز" onPress={send} busy={busy} disabled={phone.length < 9} />
        </>
      ) : (
        <>
          <T muted>اكتب الرمز اللي وصلك على {phone}</T>
          <Input placeholder="______" keyboardType="number-pad" value={code} onChangeText={setCode} maxLength={6}
            textContentType="oneTimeCode" autoComplete="sms-otp" />
          <ErrorText msg={err} />
          <Button title="دخول" onPress={verify} busy={busy} disabled={code.length !== 6} />
          <Button title="غيّر الرقم" kind="ghost" onPress={() => { setStep("phone"); setCode(""); }} />
        </>
      )}
    </Screen>
  );
}
