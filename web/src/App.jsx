import React, { useEffect, useMemo, useState } from "react";
import { loadStaticBundle } from "./services/dataLoader.js";
import { DATA_STATUSES, resolveDataStatus } from "./domain/dataStatus.js";
import { classifyTierFromMeta } from "./domain/riskEvaluator.js";
import { evaluateHypotheticalHouse } from "./domain/damageModel.js";
import StatusBanner from "./components/StatusBanner.jsx";
import EvidencePanel from "./components/EvidencePanel.jsx";
import ReplayChart from "./components/ReplayChart.jsx";
import House3DViewport from "./components/House3DViewport.jsx";
import SimulationControls from "./components/SimulationControls.jsx";
import MiniContextMap from "./components/MiniContextMap.jsx";

export default function App() {
  const [bundle, setBundle] = useState(null);
  const [error, setError] = useState(null);

  // App state: Replay (default) | What-If | Dev Fixture (dev-only)
  const [appMode, setAppMode] = useState("replay");
  const [selectedIndex, setSelectedIndex] = useState(0);
  const [isPlaying, setIsPlaying] = useState(false);

  // What-If & hypothetical house parameters
  const [whatIfFreeboardCm, setWhatIfFreeboardCm] = useState(20);
  const [floorAboveBankCm, setFloorAboveBankCm] = useState(20);
  const [rainVisualMmHr, setRainVisualMmHr] = useState(0);

  // Dev-only synthetic fixture state
  const [activeFixture, setActiveFixture] = useState(null);

  useEffect(() => {
    loadStaticBundle()
      .then((data) => {
        setBundle(data);
        const peakIdx = data.replay?.peak_overflow_hour?.index ?? 0;
        setSelectedIndex(peakIdx);
        const peakFb = data.replay?.peak_overflow_hour?.min_freeboard_cm ?? 0;
        setWhatIfFreeboardCm(peakFb);
      })
      .catch((err) => setError(err?.message || "โหลดข้อมูลล้มเหลว"));
  }, []);

  // Playback timer for Replay scrubber
  useEffect(() => {
    if (!isPlaying || !bundle) return undefined;
    const total = bundle.replay.timeline.length;
    const timer = setInterval(() => {
      setSelectedIndex((prev) => {
        if (prev >= total - 1) {
          setIsPlaying(false);
          return prev;
        }
        return prev + 1;
      });
    }, 450);
    return () => clearInterval(timer);
  }, [isPlaying, bundle]);

  const currentHour = bundle?.replay?.timeline?.[selectedIndex] || null;

  // Derive active data status, freeboard, risk tier, and hypothetical house state
  const derived = useMemo(() => {
    if (!bundle) return null;

    if (import.meta.env.DEV && activeFixture) {
      const ds = activeFixture.data_status;
      const tier = classifyTierFromMeta(null, bundle.meta.risk_tiers, ds);
      const houseEval = evaluateHypotheticalHouse({
        freeboardCm: null,
        floorAboveBankCm,
        dataStatus: ds,
      });
      return {
        effectiveMode: "dev_fixture",
        dataStatus: ds,
        activeFreeboardCm: null,
        activeTier: tier,
        houseEval,
      };
    }

    if (appMode === "whatif") {
      const ds = DATA_STATUSES.NORMAL;
      const tier = classifyTierFromMeta(whatIfFreeboardCm, bundle.meta.risk_tiers, ds);
      const houseEval = evaluateHypotheticalHouse({
        freeboardCm: whatIfFreeboardCm,
        floorAboveBankCm,
        dataStatus: ds,
      });
      return {
        effectiveMode: "whatif",
        dataStatus: ds,
        activeFreeboardCm: whatIfFreeboardCm,
        activeTier: tier,
        houseEval,
      };
    }

    // Replay mode (real 72-hour Bangkok grid)
    const ds = resolveDataStatus({
      usableForFreeboard: bundle.station.usable_for_freeboard,
      minFreeboardM: currentHour?.min_freeboard_m,
      explicitStatus: currentHour?.data_status,
    });
    const fbCm = currentHour?.min_freeboard_cm ?? null;
    const tier = classifyTierFromMeta(fbCm, bundle.meta.risk_tiers, ds);
    const houseEval = evaluateHypotheticalHouse({
      freeboardCm: fbCm,
      floorAboveBankCm,
      dataStatus: ds,
    });

    return {
      effectiveMode: "replay",
      dataStatus: ds,
      activeFreeboardCm: fbCm,
      activeTier: tier,
      houseEval,
    };
  }, [bundle, appMode, currentHour, whatIfFreeboardCm, floorAboveBankCm, activeFixture]);

  if (error) {
    return (
      <div className="state-screen">
        <h1>ไม่สามารถโหลดข้อมูลเหตุการณ์ได้</h1>
        <p>{error}</p>
      </div>
    );
  }

  if (!bundle || !derived) {
    return (
      <div className="state-screen">
        <p>กำลังโหลดข้อมูลเหตุการณ์แขวงอนุสาวรีย์ (24–26 ก.ย. 2569)...</p>
      </div>
    );
  }

  function handleSelectIndex(idx) {
    setActiveFixture(null);
    setAppMode("replay");
    setSelectedIndex(idx);
    const hr = bundle.replay.timeline[idx];
    if (hr && hr.min_freeboard_cm !== null) {
      setWhatIfFreeboardCm(hr.min_freeboard_cm);
    }
  }

  function handleChangeFreeboard(val) {
    setIsPlaying(false);
    setActiveFixture(null);
    setAppMode("whatif");
    setWhatIfFreeboardCm(val);
  }

  function handleSelectDevFixture(fx) {
    setIsPlaying(false);
    setActiveFixture(fx);
    if (!fx) {
      setAppMode("replay");
    }
  }

  return (
    <div className="app-shell">
      <StatusBanner
        meta={bundle.meta}
        appMode={derived.effectiveMode}
        dataStatus={derived.dataStatus}
        activeFixture={activeFixture}
        devFixtures={bundle.devFixtures}
        onSelectDevFixture={handleSelectDevFixture}
      />

      <main className="main-grid">
        {/* Left/Primary Column: Replay Chart + Evidence Panel (Core) + Mini Map */}
        <div className="col-primary">
          <ReplayChart
            replay={bundle.replay}
            selectedIndex={selectedIndex}
            onSelectIndex={handleSelectIndex}
            isPlaying={isPlaying}
            onTogglePlay={() => {
              setActiveFixture(null);
              setAppMode("replay");
              setIsPlaying((p) => !p);
            }}
            onResetReplay={() => {
              setIsPlaying(false);
              handleSelectIndex(0);
            }}
            appMode={derived.effectiveMode}
          />

          <EvidencePanel
            meta={bundle.meta}
            station={bundle.station}
            replay={bundle.replay}
            currentHour={currentHour}
            activeTier={derived.activeTier}
            activeFreeboardCm={derived.activeFreeboardCm}
            dataStatus={derived.dataStatus}
            appMode={derived.effectiveMode}
          />

          <MiniContextMap khwaengMap={bundle.khwaengMap} activeTier={derived.activeTier} />
        </div>

        {/* Right Column: 3D Hypothetical House + Simulation Controls */}
        <div className="col-secondary">
          <House3DViewport
            freeboardCm={derived.activeFreeboardCm}
            floorAboveBankCm={floorAboveBankCm}
            rainVisualMmHr={rainVisualMmHr}
            houseEval={derived.houseEval}
            dataStatus={derived.dataStatus}
            activeFixture={activeFixture}
          />

          <SimulationControls
            appMode={derived.effectiveMode}
            onEnterWhatIf={() => {
              setIsPlaying(false);
              setActiveFixture(null);
              setAppMode("whatif");
            }}
            onReturnReplay={() => {
              setActiveFixture(null);
              setAppMode("replay");
            }}
            freeboardCm={derived.activeFreeboardCm}
            onChangeFreeboard={handleChangeFreeboard}
            floorAboveBankCm={floorAboveBankCm}
            onChangeFloorAboveBank={setFloorAboveBankCm}
            rainVisualMmHr={rainVisualMmHr}
            onChangeRainVisual={setRainVisualMmHr}
            houseEval={derived.houseEval}
            peakOverflowCm={bundle.replay.peak_overflow_hour.min_freeboard_cm}
          />
        </div>
      </main>
    </div>
  );
}
