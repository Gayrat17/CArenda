"use client";

import React, { useState } from "react";
import { FileSpreadsheet } from "lucide-react";
import { downloadSingleContractExcel } from "@/lib/api";
import { notifyError } from "@/lib/notify";
import { formatDate, formatPercent, formatUSD } from "@/lib/utils";
import { Contract } from "@/types/fleet";
import { Button } from "@/components/ui/Button";
import { Fact, Facts } from "@/components/ui/Facts";

/** What was agreed when the contract was made, and its Excel file. */
export function ContractTerms({ contract }: { contract: Contract }) {
  const [downloading, setDownloading] = useState(false);

  const handleDownload = async () => {
    try {
      setDownloading(true);
      const plate = contract.plate_number.replace(/\s+/g, "");
      await downloadSingleContractExcel(contract.id, `shartnoma_${plate ? `${plate}_` : ""}${contract.id}.xlsx`);
    } catch (err: unknown) {
      notifyError(err, "Excel hisobotini yuklab olishda xatolik yuz berdi.");
    } finally {
      setDownloading(false);
    }
  };

  return (
    <section className="mt-5">
      <h3 className="mb-2.5 font-semibold">Shartnoma shartlari</h3>
      <div className="rounded-control bg-soft p-3.5">
        <Facts>
          {contract.invite_code && <Fact label="Shartnoma raqami">{contract.invite_code}</Fact>}
          <Fact label="Boshlangan sana">{formatDate(contract.start_date)}</Fact>
          <Fact label="Muddati">{contract.months_count} oy</Fact>
          <Fact label="To'lov kuni">har oyning {contract.payment_day}-kuni</Fact>
          <Fact label="Mashina narxi">{formatUSD(contract.car_price)}</Fact>
          <Fact label="Boshlang'ich to'lov" tone="paid">
            {formatUSD(contract.initial_payment)}
          </Fact>
          <Fact label="Qolgan qarz asosi">{formatUSD(contract.principal_amount)}</Fact>
          <Fact label="Yillik ustama">{formatPercent(contract.annual_percent)}%</Fact>
          <Fact label="Jami summa">{formatUSD(contract.total_amount)}</Fact>
          <Fact label="Oylik to'lov" strong>
            {formatUSD(contract.monthly_amount)}
          </Fact>
        </Facts>
      </div>
      <Button
        size="l"
        wide
        icon={FileSpreadsheet}
        className="mt-2"
        state={downloading ? "busy" : undefined}
        onClick={handleDownload}
      >
        Excel yuklab olish
      </Button>
    </section>
  );
}
