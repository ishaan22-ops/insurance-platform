import type { Premium } from "../api/types";
import { Money } from "./ui";

export function PremiumBreakdown({ premium }: { premium: Premium }) {
  const comprehensive = Number(premium.idv) > 0;
  return (
    <table className="breakdown">
      <tbody>
        {comprehensive && (
          <>
            <tr><td className="muted">Insured declared value (IDV)</td><td className="num"><Money value={premium.idv} /></td></tr>
            <tr><td>Own-damage premium</td><td className="num"><Money value={premium.own_damage_premium} /></td></tr>
            {premium.ncb_percent > 0 && (
              <tr>
                <td>No-claim bonus ({premium.ncb_percent}%)</td>
                <td className="num">−<Money value={premium.ncb_discount} /></td>
              </tr>
            )}
          </>
        )}
        <tr><td>Third-party premium</td><td className="num"><Money value={premium.third_party_premium} /></td></tr>
        <tr><td>GST (18%)</td><td className="num"><Money value={premium.gst} /></td></tr>
        <tr className="total"><td>Total premium</td><td className="num"><Money value={premium.total_premium} /></td></tr>
      </tbody>
    </table>
  );
}
