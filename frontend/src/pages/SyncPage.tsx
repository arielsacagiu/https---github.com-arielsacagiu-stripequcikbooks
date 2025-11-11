import React, { useEffect, useState } from "react";
import api from "../lib/api";

const SyncPage: React.FC = () => {
  const [schedule, setSchedule] = useState<{ interval_hours: number } | null>(null);
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    api.get("/sync/schedule").then(r => setSchedule(r.data));
  }, []);

  const runSync = async () => {
    setLoading(true);
    try {
      await api.post("/sync/run");
      alert("Sync started");
    } catch (e) {
      alert("Sync failed");
    }
    setLoading(false);
  };

  const updateSchedule = async (hours: number) => {
    try {
      await api.post("/sync/schedule", { interval_hours: hours });
      setSchedule({ interval_hours: hours });
    } catch (e) {
      alert("Update failed");
    }
  };

  return (
    <div>
      <h1 className="text-2xl font-bold mb-4">Sync Settings</h1>
      {schedule && (
        <div className="space-y-4">
          <div>
            <label className="block text-sm font-medium">Sync Interval (hours)</label>
            <input
              type="number"
              value={schedule.interval_hours}
              onChange={e => setSchedule({ interval_hours: +e.target.value })}
              className="border rounded px-3 py-2"
            />
            <button
              onClick={() => updateSchedule(schedule.interval_hours)}
              className="ml-2 bg-blue-600 text-white px-4 py-2 rounded"
            >
              Update
            </button>
          </div>
          <button
            onClick={runSync}
            disabled={loading}
            className="bg-green-600 text-white px-4 py-2 rounded disabled:opacity-50"
          >
            {loading ? "Running..." : "Run Sync Now"}
          </button>
        </div>
      )}
    </div>
  );
};

export default SyncPage;
