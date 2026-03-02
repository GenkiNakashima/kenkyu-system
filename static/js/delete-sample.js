// templates/static/js/delete-sample.js
// 問題削除機能のために追加するJavaScriptコード

document.addEventListener('DOMContentLoaded', function() {
    // 削除ボタンのイベントリスナー
    const deleteButtons = document.querySelectorAll('.delete-sample-btn');
    deleteButtons.forEach(button => {
        button.addEventListener('click', function(e) {
            // data属性からサンプルIDとタイトルを取得
            const sampleId = this.getAttribute('data-sample-id');
            const sampleTitle = this.getAttribute('data-sample-title');
            
            // 確認ダイアログのテキストを設定
            const confirmText = `問題「${sampleTitle}」を削除してもよろしいですか？この操作は取り消せません。`;
            
            // 確認ダイアログを表示
            if (confirm(confirmText)) {
                // フォームを作成して送信
                const form = document.createElement('form');
                form.method = 'POST';
                form.action = '/admin/delete_questions';
                form.style.display = 'none';
                
                // サンプルIDを設定
                const sampleIdInput = document.createElement('input');
                sampleIdInput.type = 'hidden';
                sampleIdInput.name = 'sample_id';
                sampleIdInput.value = sampleId;
                form.appendChild(sampleIdInput);
                
                // アクション種類を設定
                const actionInput = document.createElement('input');
                actionInput.type = 'hidden';
                actionInput.name = 'action';
                actionInput.value = 'delete_sample_with_data';
                form.appendChild(actionInput);
                
                // ドキュメントに追加して送信
                document.body.appendChild(form);
                form.submit();
            }
        });
    });
    
    // Bootstrap 5のモーダル確認ボタンのイベントリスナー
    const deleteModalButtons = document.querySelectorAll('.delete-confirm-btn');
    deleteModalButtons.forEach(button => {
        button.addEventListener('click', function(e) {
            // 対応するフォームを送信
            const form = this.closest('form');
            if (form) {
                form.submit();
            }
        });
    });
});