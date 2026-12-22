// P의 하루 화면 동작. 입력 화면과 추천 화면이 같이 쓴다.
(function () {
  var $ = function (s) { return document.querySelector(s); };
  var form = $('#ask');
  var status = $('#status');

  if (form) {
    var place = form.elements.place, lat = form.elements.lat, lng = form.elements.lng;

    // 시간 칸에 "~"가 있으면 문장을 "사이에"로 맞춘다.
    var after = form.elements.time.parentNode.querySelector('span');
    var syncWord = function () { after.textContent = /~|부터/.test(form.elements.time.value) ? '사이에' : '이후에'; };
    form.elements.time.addEventListener('input', syncWord);
    syncWord();

    // 위치를 직접 고치면 현재 위치 좌표는 버린다.
    place.addEventListener('input', function () { lat.value = ''; lng.value = ''; });

    $('#use-location').addEventListener('click', function () {
      if (!navigator.geolocation) { status.textContent = '이 브라우저는 위치를 알려 주지 않아요. 동네 이름을 적어 주세요.'; return; }
      status.textContent = '현재 위치를 확인하고 있어요…';
      navigator.geolocation.getCurrentPosition(
        function (p) {
          lat.value = p.coords.latitude.toFixed(6);
          lng.value = p.coords.longitude.toFixed(6);
          place.value = '현재 위치';
          status.textContent = '현재 위치로 채웠어요.';
        },
        function () { status.textContent = '위치 권한이 없어요. 동네 이름이나 건물 이름을 직접 적어 주세요.'; },
        { timeout: 10000 }
      );
    });

    form.addEventListener('submit', function (e) {
      var nowMode = e.submitter && e.submitter.hasAttribute('data-now');
      var empty = (nowMode ? ['place'] : ['movie', 'day', 'time', 'place']).filter(function (n) {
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
      var btn = e.submitter || document.querySelector('button[data-find]');
      btn.disabled = true;
      btn.textContent = '찾는 중…';
      status.textContent = nowMode ? '지금 출발해서 볼 수 있는 영화를 찾고 있어요.' : '가까운 극장의 시간표를 확인하고 있어요.';
    });

    document.querySelectorAll('[data-fill-movie]').forEach(function (b) {
      b.addEventListener('click', function () { form.elements.movie.value = b.dataset.fillMovie; form.requestSubmit(); });
    });
  }

  // 추천 화면: 가는 길 보기
  var show = $('#show-way');
  if (!show) return;
  var way = $('#way'), body = $('#way-body'), data = null, mode = 'transit';
  var esc = function (s) { var d = document.createElement('div'); d.textContent = String(s); return d.innerHTML; };
  var won = function (n) { return n.toLocaleString('ko-KR') + '원'; };
  var km = function (x) { return x < 1 ? Math.round(x * 1000) + 'm' : x.toFixed(1) + 'km'; };
  var fallback = function () {
    return '<p class="sub">이 길은 불러오지 못했어요. <a href="' + esc(data.kakaoUrl) + '" target="_blank" rel="noopener">카카오맵에서 길찾기</a></p>';
  };

  function render() {
    document.querySelectorAll('.tabs button').forEach(function (b) { b.setAttribute('aria-selected', String(b.dataset.mode === mode)); });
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
              '<br><span class="sub">' + t.legs.map(esc).join(' → ') + '</span></li>';
          }).join('') + '</ol>'
        : fallback();
    }
    body.innerHTML = html + '<p class="sub"><a href="' + esc(data.kakaoUrl) + '" target="_blank" rel="noopener">카카오맵에서 크게 보기</a></p>';
  }

  document.querySelectorAll('.tabs button').forEach(function (b) {
    b.addEventListener('click', function () { mode = b.dataset.mode; render(); });
  });

  show.addEventListener('click', function () {
    var open = way.hidden;
    way.hidden = !open;
    show.setAttribute('aria-expanded', String(open));
    if (!open || data) return;
    var d = show.dataset;
    var qs = new URLSearchParams({ name: d.name, flat: d.flat, flng: d.flng, tlat: d.tlat, tlng: d.tlng });
    fetch('/today/route?' + qs)
      .then(function (r) { if (!r.ok) throw new Error(); return r.json(); })
      .then(function (j) { data = j; if (j.near) mode = 'walk'; render(); })
      .catch(function () {
        body.innerHTML = '<p class="sub">길을 불러오지 못했어요. <a href="https://map.kakao.com/link/to/' +
          encodeURIComponent(d.name) + ',' + d.tlat + ',' + d.tlng + '" target="_blank" rel="noopener">카카오맵에서 길찾기</a></p>';
      });
  });
})();
