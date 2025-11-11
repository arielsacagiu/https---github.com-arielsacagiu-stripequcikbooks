import React, { useEffect, useState } from "react";
import api from "../lib/api";

const Dashboard: React.FC = () => {
  const [summary, setSummary] = useState<{ total_transactions: number; open_exceptions: number } | null>(null);

  useEffect(() => {
    api.get("/reports/summary").then(r => setSummary(r.data));
  }, []);

  return (
    <div>
      <h1 className="text-2xl font-bold mb-4">Dashboard</h1>
      {summary && (
        <div className="grid grid-cols-2 gap-4">
          <div className="bg-white p-4 rounded shadow">
            <div className="text-gray-500 text-sm">Total Transactions</div>
            <div className="text-2xl font-bold">{summary.total_transactions}</div>
          </div>
          <div className="bg-white p-4 rounded shadow">
            <div className="text-gray-500 text-sm">Open Exceptions</div>
            <div className="text-2xl font-bold text-red-600">{summary.open_exceptions}</div>
          </div>
        </div>
      )}
    </div>
  );
};

export default Dashboard;
