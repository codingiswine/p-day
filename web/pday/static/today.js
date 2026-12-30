// P의 하루 화면 동작. 입력 화면과 추천 화면이 같이 쓴다.
(function () {
  var $ = function (s) { return document.querySelector(s); };
  var status = $('#status');
  var busy = function (btn, label) { btn.disabled = true; btn.textContent = label; };

  // 입력 화면은 주소를 "/"로 바꿔 둔다. 되묻기·"문장 고치기" 화면에서 새로고침해도 빈 첫 화면이 뜬다.
  if ($('#ask') && (location.pathname !== '/' || location.search)) history.replaceState(null, '', '/');

  // 현재 위치로 위치 칸을 채운다. 두 폼(지금 볼 수 있는 영화, 칸 입력)이 같이 쓴다.
  var locate = function (placeEl, latEl, lngEl) {
    if (!navigator.geolocation) { status.textContent = '이 브라우저는 위치를 알려 주지 않아요. 동네 이름을 적어 주세요.'; return; }
    status.textContent = '현재 위치를 확인하고 있어요…';
    navigator.geolocation.getCurrentPosition(
      function (p) {
        latEl.value = p.coords.latitude.toFixed(6);
        lngEl.value = p.coords.longitude.toFixed(6);
        placeEl.value = '현재 위치';
        status.textContent = '현재 위치로 채웠어요.';
      },
      function () { status.textContent = '위치 권한이 없어요. 동네 이름이나 건물 이름을 직접 적어 주세요.'; },
      { timeout: 10000 }
    );
  };

  // 칸에서 엔터를 치면 브라우저는 첫 버튼(영화)을 누른 것으로 친다. 공연을 찾던 중이면 공연 버튼으로 보낸다.
  var stageButton = function (f) { return [].find.call(f.elements, function (x) { return 'stage' in x.dataset; }); };
  document.querySelectorAll('#now, #ask').forEach(function (f) {
    f.addEventListener('submit', function (e) { if (e.submitter) f.dataset.last = 'stage' in e.submitter.dataset ? 'stage' : ''; });
    f.addEventListener('keydown', function (e) {
      if (e.key !== 'Enter' || e.isComposing || e.target.tagName !== 'INPUT' || f.dataset.last !== 'stage') return;
      e.preventDefault();
      f.requestSubmit(stageButton(f));
    });
  });

  // 지금 볼 수 있는 영화: 위치가 없으면 버튼 바로 옆에 위치 칸을 연다.
  var now = $('#now');
  if (now) {
    var np = now.elements.place, nlat = now.elements.lat, nlng = now.elements.lng;
    var box = now.querySelector('.now-place'), hint = now.querySelector('.now-hint');
    np.addEventListener('input', function () { nlat.value = ''; nlng.value = ''; });
    now.querySelector('[data-locate]').addEventListener('click', function () { locate(np, nlat, nlng); });
    now.addEventListener('submit', function (e) {
      var ask = $('#ask');
      // 아래 칸에 위치를 이미 적었으면 그걸 쓴다.
      if (!np.value.trim() && !nlat.value && ask && (ask.elements.place.value.trim() || ask.elements.lat.value)) {
        np.value = ask.elements.place.value; nlat.value = ask.elements.lat.value; nlng.value = ask.elements.lng.value;
      }
      if (!np.value.trim() && !nlat.value) {
        e.preventDefault();
        box.hidden = false; hint.hidden = true;
        np.setAttribute('aria-invalid', 'true');
        np.focus();
        status.textContent = '지금 위치를 적거나 현재 위치로 채운 뒤 다시 눌러 주세요.';
        return;
      }
      var stage = e.submitter && 'stage' in e.submitter.dataset;
      busy(e.submitter || now.querySelector('[data-now]'), '찾는 중…');
      status.textContent = '지금 출발해서 볼 수 있는 ' + (stage ? '공연을' : '영화를') + ' 찾고 있어요.';
    });
  }

  // 문장 입력
  var free = $('#free');
  if (free) {
    free.addEventListener('submit', function (e) {
      if (!free.elements.text.value.trim()) {
        e.preventDefault();
        free.elements.text.focus();
        status.textContent = '하고 싶은 걸 적어 주세요.';
        return;
      }
      busy(free.querySelector('[data-free]'), '찾는 중…');
      status.textContent = '문장을 이해하고 가까운 극장의 시간표를 확인하고 있어요.';
    });
  }

  // 칸 입력
  var form = $('#ask');
  if (form) {
    var place = form.elements.place, lat = form.elements.lat, lng = form.elements.lng;

    // 시간 칸에 "~"가 있으면 문장을 "사이에"로 맞춘다.
    var after = form.querySelector('.after');
    var syncWord = function () { after.textContent = /~|부터/.test(form.elements.time.value) ? '사이에' : '이후에'; };
    form.elements.time.addEventListener('input', syncWord);
    syncWord();

    // 숫자만 쓰면 칸을 떠날 때 24시간제로 바꿔 보여 준다: "14" → "14:00", "1420" → "14:20", "12~15" → "12:00~15:00".
    var to24 = function (s) {
      var t = s.trim();
      if (!/^\d{1,4}$/.test(t)) return s;
      var h = t.length <= 2 ? +t : +t.slice(0, -2), m = t.length <= 2 ? 0 : +t.slice(-2);
      return h <= 23 && m <= 59 ? String(h).padStart(2, '0') + ':' + String(m).padStart(2, '0') : s;
    };
    form.elements.time.addEventListener('blur', function () {
      var el = form.elements.time;
      el.value = el.value.split('~').map(to24).join('~');
      syncWord();
    });

    // 날짜 칸을 누르면 달력을 연다. 고른 날은 "오늘", "내일", "12월 26일"로 칸에 적는다.
    var day = form.elements.day, pick = form.querySelector('.day-pick');
    var iso = function (d) { return d.getFullYear() + '-' + String(d.getMonth() + 1).padStart(2, '0') + '-' + String(d.getDate()).padStart(2, '0'); };
    var today = new Date();
    pick.min = iso(today);
    day.addEventListener('click', function () {
      if (pick.showPicker) { try { pick.showPicker(); } catch (e) { /* 지원하지 않으면 글자로 적는다 */ } }
    });
    pick.addEventListener('change', function () {
      if (!pick.value) return;
      var p = pick.value.split('-').map(Number);
      var diff = Math.round((new Date(p[0], p[1] - 1, p[2]) - new Date(today.getFullYear(), today.getMonth(), today.getDate())) / 864e5);
      day.value = diff === 0 ? '오늘' : diff === 1 ? '내일' : diff === 2 ? '모레' : p[1] + '월 ' + p[2] + '일';
    });

    // 위치를 직접 고치면 현재 위치 좌표는 버린다.
    place.addEventListener('input', function () { lat.value = ''; lng.value = ''; });

    $('#use-location').addEventListener('click', function () { locate(place, lat, lng); });

    form.addEventListener('submit', function (e) {
      // 영화·날짜 칸은 비워도 된다(아무 영화, 오늘).
      var empty = ['time', 'place'].filter(function (n) {
        return !form.elements[n].value.trim() && !(n === 'place' && lat.value);
      });
      ['movie', 'day', 'time', 'place'].forEach(function (n) { form.elements[n].removeAttribute('aria-invalid'); });
      if (empty.length) {
        e.preventDefault();
        var el = form.elements[empty[0]];
        el.setAttribute('aria-invalid', 'true');
        el.focus();
        status.textContent = el.getAttribute('aria-label') + ' 칸을 채워 주세요.';
        return;
      }
      var stage = e.submitter && 'stage' in e.submitter.dataset;
      busy(e.submitter || document.querySelector('button[data-find]'), '찾는 중…');
      status.textContent = stage ? '가까운 공연을 찾고 있어요.' : '가까운 극장의 시간표를 확인하고 있어요.';
    });

  }

  // 되묻기 후보 버튼: 고른 값을 그 칸에 넣고 다시 찾는다.
  document.querySelectorAll('[data-fill]').forEach(function (b) {
    b.addEventListener('click', function () {
      var target = b.dataset.fill === 'now' ? now : form;
      var name = b.dataset.fill === 'now' ? 'place' : b.dataset.fill;
      target.elements[name].value = b.dataset.value;
      if (name === 'place') { target.elements.lat.value = ''; target.elements.lng.value = ''; }
      // 공연 찾기에서 되물었으면 공연 찾기 버튼으로 다시 보낸다.
      target.requestSubmit(b.dataset.kind === 'stage' ? stageButton(target) : undefined);
    });
  });

  // 추천 화면: 카드마다 가는 길 보기
  var esc = function (s) { var d = document.createElement('div'); d.textContent = String(s); return d.innerHTML; };
  var won = function (n) { return n.toLocaleString('ko-KR') + '원'; };
  var km = function (x) { return x < 1 ? Math.round(x * 1000) + 'm' : x.toFixed(1) + 'km'; };

  document.querySelectorAll('[data-way]').forEach(function (show) {
    var way = document.getElementById(show.getAttribute('aria-controls'));
    var body = way.querySelector('.way-body');
    var tabs = way.querySelectorAll('.tabs button');
    var data = null, mode = 'transit';
    var fallback = function () {
      return '<p class="sub">이 길은 불러오지 못했어요. <a href="' + esc(data.kakaoUrl) + '" target="_blank" rel="noopener">카카오맵에서 길찾기</a></p>';
    };

    function render() {
      tabs.forEach(function (b) { b.setAttribute('aria-selected', String(b.dataset.mode === mode)); });
      if (!data) return;
      var html;
      if (mode === 'car') {
        html = data.car
          ? '<p>차로 ' + data.car.minutes + '분 · ' + km(data.car.km) + '</p><p class="sub">택시 ' + (data.car.taxiFare ? '약 ' + won(data.car.taxiFare) : '요금 정보 없음') + '</p>'
          : fallback();
      } else if (mode === 'walk') {
        html = data.walk ? '<p>걸어서 ' + data.walk.minutes + '분 · ' + km(data.walk.km) + '</p>' : fallback();
      } else if (data.near) {
        html = '<p>가까워서 걸어가는 편이 빨라요.' + (data.walk ? ' 걸어서 ' + data.walk.minutes + '분이에요.' : '') + '</p>';
      } else {
        html = data.transit && data.transit.length
          ? '<ol>' + data.transit.map(function (t) {
              return '<li>총 ' + t.minutes + '분 · 환승 ' + t.transfers + '번 · ' + (t.fare ? won(t.fare) : '요금 정보 없음') +
                '<ol class="steps">' + t.steps.map(function (s) { return '<li>' + esc(s) + '</li>'; }).join('') + '</ol></li>';
            }).join('') + '</ol>'
          : fallback();
      }
      body.innerHTML = html + '<p class="sub"><a href="' + esc(data.kakaoUrl) + '" target="_blank" rel="noopener">카카오맵에서 크게 보기</a></p>';
    }

    tabs.forEach(function (b) { b.addEventListener('click', function () { mode = b.dataset.mode; render(); }); });

    show.addEventListener('click', function () {
      var open = way.hidden;
      way.hidden = !open;
      show.setAttribute('aria-expanded', String(open));
      if (!open || data) return;
      var d = show.dataset;
      var qs = new URLSearchParams({ flat: d.flat, flng: d.flng, tlat: d.tlat, tlng: d.tlng });
      fetch('/today/route?' + qs)
        .then(function (r) { if (!r.ok) throw new Error(); return r.json(); })
        .then(function (j) { data = j; if (j.near) mode = 'walk'; render(); })
        .catch(function () {
          body.innerHTML = '<p class="sub">길을 불러오지 못했어요. <a href="https://map.kakao.com/link/to/' +
            encodeURIComponent(d.name) + ',' + d.tlat + ',' + d.tlng + '" target="_blank" rel="noopener">카카오맵에서 길찾기</a></p>';
        });
    });
  });
})();
