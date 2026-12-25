import type { ReactNode } from "react";
import { ActivityIndicator, Pressable, StyleSheet, Text, TextInput, View, type TextInputProps } from "react-native";

export const C = { brand: "#0E5A8A", bg: "#F5F7FA", card: "#FFFFFF", text: "#1B2430", muted: "#6B7785",
  border: "#E2E8F0", danger: "#C0392B", ok: "#1E8449", gold: "#B7950B" };

export function Screen({ children }: { children: ReactNode }) {
  return <View style={s.screen}>{children}</View>;
}
export function Card({ children, onPress }: { children: ReactNode; onPress?: () => void }) {
  return onPress
    ? <Pressable onPress={onPress} style={({ pressed }) => [s.card, pressed && { opacity: 0.7 }]}>{children}</Pressable>
    : <View style={s.card}>{children}</View>;
}
export function Title({ children }: { children: ReactNode }) {
  return <Text style={s.title}>{children}</Text>;
}
export function T({ children, muted, bold, style }: { children: ReactNode; muted?: boolean; bold?: boolean; style?: object }) {
  return <Text style={[s.t, muted && { color: C.muted, fontSize: 13 }, bold && { fontWeight: "700" }, style]}>{children}</Text>;
}
export function Button({ title, onPress, kind = "primary", busy, disabled }:
  { title: string; onPress: () => void; kind?: "primary" | "ghost" | "danger"; busy?: boolean; disabled?: boolean }) {
  const bg = kind === "primary" ? C.brand : kind === "danger" ? C.danger : "transparent";
  return (
    <Pressable accessibilityRole="button" disabled={busy || disabled} onPress={onPress}
      style={[s.btn, { backgroundColor: bg, opacity: disabled ? 0.5 : 1 }, kind === "ghost" && s.ghost]}>
      {busy ? <ActivityIndicator color="#fff" /> :
        <Text style={[s.btnText, kind === "ghost" && { color: C.brand }]}>{title}</Text>}
    </Pressable>
  );
}
/** Phones set to Arabic type ١٢٣ and "٫" for the decimal point; numbers need 123 and ".". */
export const latinDigits = (t: string) => t.replace(/[٠-٩]/g, (d) => String(d.charCodeAt(0) - 0x0660))
  .replace(/[۰-۹]/g, (d) => String(d.charCodeAt(0) - 0x06f0)).replace(/٫/g, ".");
const NUMBER_PADS = ["number-pad", "decimal-pad", "numeric", "phone-pad"];
export function Input(props: TextInputProps) {
  const numeric = NUMBER_PADS.includes(props.keyboardType ?? "");
  return <TextInput placeholderTextColor={C.muted} {...props} style={[s.input, props.style]}
    onChangeText={numeric ? (t) => props.onChangeText?.(latinDigits(t)) : props.onChangeText} />;
}
export function Chip({ label, on, onPress }: { label: string; on?: boolean; onPress: () => void }) {
  return (
    <Pressable onPress={onPress} style={[s.chip, on && { backgroundColor: C.brand, borderColor: C.brand }]}>
      <Text style={{ color: on ? "#fff" : C.text, fontSize: 13 }}>{label}</Text>
    </Pressable>
  );
}
export function Stars({ value }: { value: number | null | undefined }) {
  return <Text style={{ color: C.gold }}>{value ? `★ ${value.toFixed(1)}` : "—"}</Text>;
}
export function ErrorText({ msg }: { msg?: string | null }) {
  return msg ? <Text style={{ color: C.danger, marginVertical: 6, textAlign: "right" }}>{msg}</Text> : null;
}
export function Loading() {
  return <View style={{ padding: 32 }}><ActivityIndicator color={C.brand} /></View>;
}

const s = StyleSheet.create({
  screen: { flex: 1, backgroundColor: C.bg, padding: 16 },
  card: { backgroundColor: C.card, borderRadius: 12, padding: 14, marginBottom: 10, borderWidth: 1, borderColor: C.border },
  title: { fontSize: 20, fontWeight: "700", color: C.text, marginBottom: 12, textAlign: "right" },
  t: { fontSize: 15, color: C.text, textAlign: "right", marginVertical: 2 },
  btn: { borderRadius: 10, paddingVertical: 13, alignItems: "center", marginVertical: 6 },
  ghost: { borderWidth: 1, borderColor: C.brand },
  btnText: { color: "#fff", fontSize: 16, fontWeight: "600" },
  input: { backgroundColor: "#fff", borderWidth: 1, borderColor: C.border, borderRadius: 10, padding: 12,
    fontSize: 16, textAlign: "right", marginVertical: 6, color: C.text },
  chip: { borderWidth: 1, borderColor: C.border, borderRadius: 18, paddingHorizontal: 12, paddingVertical: 6,
    margin: 3, backgroundColor: "#fff" },
});
