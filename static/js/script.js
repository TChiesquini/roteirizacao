document.getElementById('form-entregas').addEventListener('submit', async (e) => {
    e.preventDefault();
    
    const checkboxes = document.querySelectorAll('input[name="selecionado"]:checked');
    const pedidosSelecionados = Array.from(checkboxes).map(cb => cb.value);
    
    if (pedidosSelecionados.length === 0) {
        alert('Por favor, selecione pelo menos uma entrega.');
        return;
    }
    
    // Mostrar loading
    const btnSubmit = e.target.querySelector('button[type="submit"]');
    const originalBtnText = btnSubmit.innerHTML;
    btnSubmit.innerHTML = '<i class="fas fa-spinner fa-spin"></i> Processando...';
    btnSubmit.disabled = true;
    
    try {
        const response = await fetch('/calcular-rotas', {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json'
            },
            body: JSON.stringify({ pedidos: pedidosSelecionados })
        });
        
        const data = await response.json();
        
        if (response.ok) {
            exibirResultados(data);
        } else {
            showError(data.error || 'Erro desconhecido ao processar as rotas');
        }
    } catch (error) {
        showError('Erro na conexão com o servidor: ' + error.message);
    } finally {
        // Restaurar botão
        btnSubmit.innerHTML = originalBtnText;
        btnSubmit.disabled = false;
    }
});

function exibirResultados(data) {
    const resultadosDiv = document.getElementById('resultados');
    const detalhesDiv = document.getElementById('detalhes-rotas');
    
    resultadosDiv.classList.remove('hidden');
    detalhesDiv.innerHTML = '';
    
    // Exibe resumo
    const resumo = document.createElement('div');
    resumo.className = 'resumo';
    resumo.innerHTML = `
        <div class="resumo-item">
            <h4>Total de veículos</h4>
            <p>${data.total_veiculos}</p>
        </div>
        <div class="resumo-item">
            <h4>Entregas programadas</h4>
            <p>${data.rotas.reduce((acc, rota) => acc + rota.entregas.length, 0)}</p>
        </div>
        <div class="resumo-item">
            <h4>Distância total</h4>
            <p>${data.rotas.reduce((acc, rota) => acc + rota.distancia_km, 0).toFixed(2)} km</p>
        </div>
        <div class="resumo-item">
            <h4>Custo total estimado</h4>
            <p>R$ ${data.custo_total.toFixed(2)}</p>
        </div>
    `;
    detalhesDiv.appendChild(resumo);
    
    // Exibe detalhes de cada rota
    data.rotas.forEach(rota => {
        const rotaDiv = document.createElement('div');
        rotaDiv.className = 'rota';
        rotaDiv.innerHTML = `
            <div class="rota-header">
                <h3><i class="fas fa-truck"></i> Veículo ${rota.veiculo}</h3>
                <div class="rota-metrics">
                    <div class="metric">
                        <div class="metric-label">Distância</div>
                        <div class="metric-value">${rota.distancia_km} km</div>
                    </div>
                    <div class="metric">
                        <div class="metric-label">Tempo</div>
                        <div class="metric-value">${rota.tempo}</div>
                    </div>
                    <div class="metric">
                        <div class="metric-label">Custo</div>
                        <div class="metric-value">R$ ${rota.custo.toFixed(2)}</div>
                    </div>
                </div>
            </div>
            
            <h4><i class="fas fa-list-ol"></i> Entregas:</h4>
            <ol class="entregas-list">
                ${rota.entregas.map((e, index) => `
                    <li class="entrega-item">
                        <strong>#${index + 1} - Pedido ${e.pedido}</strong><br>
                        <span>${e.cliente} (${e.peso} kg)</span><br>
                        <small><i class="fas fa-map-marker-alt"></i> ${e.endereco}</small>
                    </li>
                `).join('')}
            </ol>
            
            <div class="acoes">
                <a href="${rota.mapa_url}" target="_blank" class="btn btn-mapa">
                    <i class="fas fa-map"></i> Ver Mapa Detalhado
                </a>
                <a href="${rota.google_maps_url}" target="_blank" class="btn btn-mapa">
                    <i class="fab fa-google"></i> Abrir no Google Maps
                </a>
            </div>
        `;
        detalhesDiv.appendChild(rotaDiv);
    });
    
    // Rolagem suave para os resultados
    resultadosDiv.scrollIntoView({ behavior: 'smooth' });
}

function showError(message) {
    alert(message);
    console.error(message);
}