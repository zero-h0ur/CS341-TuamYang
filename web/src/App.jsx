import React, { useEffect, useRef, useState } from "react";
import { Waves } from "lucide-react";
import { loadStaticBundle } from "./services/dataLoader.js";
import { HomePage } from "./StoryPages.jsx";
import ExplorePage from "./ExplorePage.jsx";
import MonthlyPage from "./MonthlyPage.jsx";

const pages = [
  { id: "home", label: "ภาพรวม", href: "#/" },
  { id: "explore", label: "สำรวจเหตุการณ์", href: "#/explore" },
  { id: "monthly", label: "ติดตามรายเดือน", href: "#/monthly" },
];

function readRoute() {
  const rawHash = window.location.hash.slice(1) || "/";
  const [rawPath, queryStr = ""] = rawHash.split("?");
  const params = new URLSearchParams(queryStr);
  const hourParam = params.get("hour");
  const hour = hourParam !== null && /^\d+$/.test(hourParam) ? Number(hourParam) : null;
  const windowParam = params.get("window") || "sep24_26";
  const modeParam = params.get("mode") || "real";
  const dateParam = params.get("date");
  const date = dateParam && /^\d{4}-\d{2}-\d{2}$/.test(dateParam) ? dateParam : null;

  // Legacy hash redirects into unified #/explore
  if (rawPath === "/replay") {
    return { page: pages[1], windowId: windowParam, hour, mode: modeParam, focusSection: null };
  }
  if (rawPath === "/simulate") {
    return { page: pages[1], windowId: windowParam, hour, mode: "whatif", focusSection: null };
  }
  if (rawPath === "/analysis") {
    return { page: pages[1], windowId: windowParam, hour, mode: modeParam, focusSection: "comparison" };
  }

  const page = pages.find((item) => item.href === "#" + rawPath) || pages[0];
  return { page, windowId: windowParam, hour, mode: modeParam, focusSection: null, date };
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
        ) : page === "home" ? (
          <HomePage bundle={bundle} />
        ) : page === "monthly" ? (
          <MonthlyPage
            key={`${route.date}-${route.hour}`}
            bundle={bundle}
            initialDate={route.date}
            initialHour={route.hour}
          />
        ) : (
          <ExplorePage
            key={`${route.windowId}-${route.hour}-${route.mode}`}
            bundle={bundle}
            initialWindow={route.windowId}
            initialHour={route.hour}
            initialMode={route.mode}
            focusSection={route.focusSection}
          />
        )}
      </main>
      <footer className="site-footer">
        <div className="site-width footer-inner">
          <span>โครงการ CS341 · ข้อมูลจาก ThaiWater, POPNIX และ Traffy Fondue</span>
          <span>ข้อมูลย้อนหลังเพื่อการศึกษา ไม่ใช่คำเตือนภัย</span>
        </div>
      </footer>
    </div>
  );
}
