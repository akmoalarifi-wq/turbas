import qrcode from "qrcode-generator";
import { View } from "react-native";

/** QR code drawn with plain views (no native module), e.g. the ZATCA invoice QR. */
export function QR({ value, size = 160 }: { value: string; size?: number }) {
  const q = qrcode(0, "M");
  q.addData(value, "Byte");
  q.make();
  const n = q.getModuleCount();
  const cell = size / n;
  const rows = [];
  for (let r = 0; r < n; r++) {
    const cells = [];
    for (let c = 0; c < n; c++) cells.push(<View key={c} style={{ width: cell, height: cell, backgroundColor: q.isDark(r, c) ? "#000" : "#fff" }} />);
    rows.push(<View key={r} style={{ flexDirection: "row" }}>{cells}</View>);
  }
  return <View style={{ padding: cell * 2, backgroundColor: "#fff", alignSelf: "center" }}>{rows}</View>;
}
