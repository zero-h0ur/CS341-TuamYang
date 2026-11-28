import React, { lazy, Suspense, useEffect, useRef, useState } from "react";
import { Waves } from "lucide-react";
import { loadStaticBundle } from "./services/dataLoader.js";
import { HomePage, ReplayPage } from "./StoryPages.jsx";
import EvidencePanel from "./components/EvidencePanel.jsx";

const SimulationPage = lazy(() => import("./SimulationPage.jsx"));

const pages = [
  { id: "home", label: "ภาพรวม", href: "#/" },
  { id: "replay", label: "เหตุการณ์ย้อนหลัง", href: "#/replay" },
  { id: "analysis", label: "ผลวิเคราะห์", href: "#/analysis" },
  { id: "simulate", label: "ทดลองบ้าน 3D", href: "#/simulate" },
];

function readRoute() {
  const [path, hour] = window.location.hash.slice(1).split("?");
  const page = pages.find((item) => item.href === "#" + path);
  const index = new URLSearchParams(hour).get("hour");
  return { page: page || pages[0], hour: index !== null && /^\d+$/.test(index) ? Number(index) : null };
}

export default function App() {
  const [route, setRoute] = useState(readRoute);
  const [bundle, setBundle] = useState(null);
  const [error, setError] = useState(false);
  const [attempt, setAttempt] = useState(0);
  const mainRef = useRef(null);

  useEffect(() => {
    function navigate() {
      setRoute(readRoute());
      window.scrollTo(0, 0);
      mainRef.current?.focus({ preventScroll: true });
    }

    window.addEventListener("hashchange", navigate);
    return () => window.removeEventListener("hashchange", navigate);
  }, []);

  useEffect(() => {
    document.title = route.page.label + " | ท่วมยัง";
  }, [route.page]);

  useEffect(() => {
    let active = true;
    loadStaticBundle().then(
      (data) => { if (active) setBundle(data); },
      () => { if (active) setError(true); },
    );
    return () => { active = false; };
  }, [attempt]);

  const page = route.page.id;

  return (
    <div className="site">
      <a className="skip-link" href="#main-content" onClick={(event) => {
        event.preventDefault();
        mainRef.current?.focus();
      }}>ข้ามไปยังเนื้อหา</a>
      <header className="site-header">
        <div className="site-width site-header-inner">
          <a className="brand" href="#/" aria-label="ท่วมยัง หน้าแรก">
            <span className="brand-mark"><Waves aria-hidden="true" size={21} strokeWidth={1.7} /></span>
            <strong>ท่วมยัง</strong>
          </a>
          <nav className="site-nav" aria-label="เมนูหลัก">
            {pages.map((item) => (
              <a key={item.id} href={item.href} aria-current={page === item.id ? "page" : undefined}>
                {item.label}
              </a>
            ))}
          </nav>
        </div>
      </header>
      <main className="site-width main-content" id="main-content" tabIndex={-1} ref={mainRef}>
        {error ? (
          <section className="page-state">
            <h1>เปิดข้อมูลเหตุการณ์ไม่ได้</h1>
            <p>ลองโหลดข้อมูลอีกครั้ง</p>
            <button className="button button-primary" type="button" onClick={() => {
              setError(false);
              setAttempt((count) => count + 1);
            }}>โหลดข้อมูลอีกครั้ง</button>
          </section>
        ) : !bundle ? (
          <p className="page-state" role="status">กำลังโหลดข้อมูลเหตุการณ์…</p>
        ) : (
          <Suspense fallback={<p className="page-state" role="status">กำลังโหลดบ้านตัวอย่าง…</p>}>
            {page === "home" && <HomePage bundle={bundle} />}
            {page === "replay" && <ReplayPage key={route.hour} bundle={bundle} initialHour={route.hour} />}
            {page === "analysis" && <EvidencePanel bundle={bundle} sourceHour={route.hour} />}
            {page === "simulate" && <SimulationPage key={route.hour} bundle={bundle} sourceHour={route.hour} />}
          </Suspense>
        )}
      </main>
      <footer className="site-footer">
        <div className="site-width footer-inner">
          <span>โครงการ CS341 · ข้อมูลจาก ThaiWater และ Traffy Fondue</span>
          <span>ข้อมูลย้อนหลังเพื่อการศึกษา · โปรดอ้างอิงประกาศทางการสำหรับสถานการณ์ปัจจุบัน</span>
        </div>
      </footer>
    </div>
  );
}
