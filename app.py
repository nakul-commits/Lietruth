from flask import Flask, render_template, request
from flask_socketio import SocketIO, emit, join_room, leave_room
import random
import os
from datetime import datetime

app = Flask(__name__)
app.config['SECRET_KEY'] = 'liehard_secret_key_2026'
socketio = SocketIO(app, cors_allowed_origins="*", async_mode='eventlet')

# Store all game rooms
rooms = {}

def generate_room_code():
    return str(random.randint(1000, 9999))

@app.route('/')
def index():
    return render_template('index.html')

@socketio.on('connect')
def handle_connect():
    print(f'Player connected: {request.sid}')

@socketio.on('disconnect')
def handle_disconnect():
    for room_code, room in list(rooms.items()):
        for player in room['players']:
            if player['id'] == request.sid:
                room['players'].remove(player)
                emit('newMessage', {
                    'type': 'system',
                    'message': f"{player['name']} left the game",
                    'timestamp': datetime.now().isoformat()
                }, to=room_code)
                
                if len(room['players']) == 0:
                    del rooms[room_code]
                else:
                    if room.get('storyteller') == request.sid and len(room['players']) > 0:
                        room['storyteller'] = room['players'][0]['id']
                    emit('updateRoom', room, to=room_code)
                break
    print(f'Player disconnected: {request.sid}')

@socketio.on('createRoom')
def handle_create_room(data):
    player_name = data.get('playerName', 'Anonymous')
    room_code = generate_room_code()
    
    rooms[room_code] = {
        'players': [{'id': request.sid, 'name': player_name}],
        'storyteller': request.sid,
        'statements': ['', '', ''],
        'lieIndex': None,
        'votes': {},
        'round': 0,
        'phase': 'lobby',
        'scores': {},
        'roundHistory': [],
        'chatHistory': []
    }
    
    join_room(room_code)
    emit('roomCreated', {'roomCode': room_code}, to=request.sid)
    emit('updateRoom', rooms[room_code], to=room_code)
    
    emit('newMessage', {
        'type': 'system',
        'message': f"{player_name} created the room",
        'timestamp': datetime.now().isoformat()
    }, to=room_code)

@socketio.on('joinRoom')
def handle_join_room(data):
    room_code = data.get('roomCode')
    player_name = data.get('playerName', 'Anonymous')
    
    if room_code not in rooms:
        emit('error', {'message': 'Room not found!'}, to=request.sid)
        return
    
    room = rooms[room_code]
    
    if room['phase'] != 'lobby':
        emit('error', {'message': 'Game already started!'}, to=request.sid)
        return
    
    for player in room['players']:
        if player['name'].lower() == player_name.lower():
            emit('error', {'message': 'Name already taken!'}, to=request.sid)
            return
    
    room['players'].append({'id': request.sid, 'name': player_name})
    join_room(room_code)
    emit('updateRoom', room, to=room_code)
    
    emit('newMessage', {
        'type': 'system',
        'message': f"{player_name} joined the game",
        'timestamp': datetime.now().isoformat()
    }, to=room_code)

@socketio.on('sendMessage')
def handle_send_message(data):
    room_code = data.get('roomCode')
    message = data.get('message', '').strip()
    
    if not message:
        return
    
    room = rooms.get(room_code)
    if not room:
        return
    
    player_name = 'Unknown'
    for player in room['players']:
        if player['id'] == request.sid:
            player_name = player['name']
            break
    
    chat_entry = {
        'type': 'player',
        'player': player_name,
        'message': message,
        'timestamp': datetime.now().isoformat()
    }
    room['chatHistory'].append(chat_entry)
    
    if len(room['chatHistory']) > 100:
        room['chatHistory'] = room['chatHistory'][-100:]
    
    emit('newMessage', chat_entry, to=room_code)

@socketio.on('startGame')
def handle_start_game(data):
    room_code = data.get('roomCode')
    room = rooms.get(room_code)
    
    if not room:
        return
    
    if len(room['players']) < 3:
        emit('error', {'message': 'Need at least 3 players!'}, to=request.sid)
        return
    
    for player in room['players']:
        room['scores'][player['id']] = 0
    
    room['phase'] = 'submitting'
    room['storyteller'] = room['players'][0]['id']
    emit('updateRoom', room, to=room_code)
    
    emit('newMessage', {
        'type': 'system',
        'message': f"Game started! {room['players'][0]['name']} is the storyteller",
        'timestamp': datetime.now().isoformat()
    }, to=room_code)

@socketio.on('submitStatements')
def handle_submit_statements(data):
    room_code = data.get('roomCode')
    statements = data.get('statements', ['', '', ''])
    lie_index = data.get('lieIndex')
    
    room = rooms.get(room_code)
    if not room:
        return
    
    if room['storyteller'] != request.sid:
        emit('error', {'message': 'Only the storyteller can submit!'}, to=request.sid)
        return
    
    if any(s.strip() == '' for s in statements):
        emit('error', {'message': 'All statements must be filled!'}, to=request.sid)
        return
    
    if lie_index is None or lie_index not in [0, 1, 2]:
        emit('error', {'message': 'Please select which statement is the lie!'}, to=request.sid)
        return
    
    room['statements'] = statements
    room['lieIndex'] = lie_index
    room['phase'] = 'voting'
    room['votes'] = {}
    emit('updateRoom', room, to=room_code)
    
    storyteller_name = ''
    for player in room['players']:
        if player['id'] == room['storyteller']:
            storyteller_name = player['name']
            break
    emit('newMessage', {
        'type': 'system',
        'message': f"{storyteller_name} submitted their statements! Time to vote!",
        'timestamp': datetime.now().isoformat()
    }, to=room_code)

@socketio.on('vote')
def handle_vote(data):
    room_code = data.get('roomCode')
    vote_index = data.get('voteIndex')
    
    room = rooms.get(room_code)
    if not room:
        return
    
    if room['phase'] != 'voting':
        return
    
    if room['storyteller'] == request.sid:
        emit('error', {'message': 'Storyteller cannot vote!'}, to=request.sid)
        return
    
    if request.sid in room['votes']:
        return
    
    room['votes'][request.sid] = vote_index
    
    voter_name = ''
    for player in room['players']:
        if player['id'] == request.sid:
            voter_name = player['name']
            break
    
    emit('newMessage', {
        'type': 'system',
        'message': f"{voter_name} cast their vote! ({len(room['votes'])}/{len([p for p in room['players'] if p['id'] != room['storyteller']])})",
        'timestamp': datetime.now().isoformat()
    }, to=room_code)
    
    voters = [p for p in room['players'] if p['id'] != room['storyteller']]
    
    if len(room['votes']) == len(voters):
        correct_votes = 0
        for voter_id, vote in room['votes'].items():
            if vote == room['lieIndex']:
                correct_votes += 1
                room['scores'][voter_id] = room['scores'].get(voter_id, 0) + 10
        
        fooled = len(voters) - correct_votes
        storyteller_points = fooled * 5
        room['scores'][room['storyteller']] = room['scores'].get(room['storyteller'], 0) + storyteller_points
        
        room['roundHistory'].append({
            'round': room['round'] + 1,
            'storyteller': room['storyteller'],
            'statements': room['statements'],
            'lieIndex': room['lieIndex'],
            'votes': room['votes'].copy(),
            'correct_votes': correct_votes,
            'fooled': fooled
        })
        
        room['phase'] = 'results'
        emit('updateRoom', room, to=room_code)
        
        emit('newMessage', {
            'type': 'system',
            'message': f"Round complete! {correct_votes} players spotted the lie!",
            'timestamp': datetime.now().isoformat()
        }, to=room_code)

@socketio.on('nextRound')
def handle_next_round(data):
    room_code = data.get('roomCode')
    room = rooms.get(room_code)
    
    if not room:
        return
    
    if room['round'] >= 5:
        room['phase'] = 'gameover'
        emit('updateRoom', room, to=room_code)
        
        winner_id = max(room['scores'], key=room['scores'].get) if room['scores'] else None
        winner_name = ''
        for player in room['players']:
            if player['id'] == winner_id:
                winner_name = player['name']
                break
        
        emit('newMessage', {
            'type': 'system',
            'message': f"🏆 GAME OVER! {winner_name} wins with {room['scores'][winner_id]} points!",
            'timestamp': datetime.now().isoformat()
        }, to=room_code)
        return
    
    room['round'] += 1
    room['phase'] = 'submitting'
    room['statements'] = ['', '', '']
    room['lieIndex'] = None
    room['votes'] = {}
    
    current_index = next((i for i, p in enumerate(room['players']) if p['id'] == room['storyteller']), 0)
    next_index = (current_index + 1) % len(room['players'])
    room['storyteller'] = room['players'][next_index]['id']
    
    emit('updateRoom', room, to=room_code)
    
    storyteller_name = ''
    for player in room['players']:
        if player['id'] == room['storyteller']:
            storyteller_name = player['name']
            break
    emit('newMessage', {
        'type': 'system',
        'message': f"Round {room['round']}! {storyteller_name} is the storyteller",
        'timestamp': datetime.now().isoformat()
    }, to=room_code)

@socketio.on('playAgain')
def handle_play_again(data):
    room_code = data.get('roomCode')
    room = rooms.get(room_code)
    
    if not room:
        return
    
    room['phase'] = 'lobby'
    room['statements'] = ['', '', '']
    room['lieIndex'] = None
    room['votes'] = {}
    room['round'] = 0
    room['scores'] = {}
    room['roundHistory'] = []
    room['storyteller'] = room['players'][0]['id']
    
    emit('updateRoom', room, to=room_code)
    
    emit('newMessage', {
        'type': 'system',
        'message': "Game reset! Ready for another round?",
        'timestamp': datetime.now().isoformat()
    }, to=room_code)

@socketio.on('newGame')
def handle_new_game(data):
    room_code = data.get('roomCode')
    room = rooms.get(room_code)
    
    if not room:
        return
    
    host = room['players'][0] if room['players'] else None
    rooms[room_code] = {
        'players': [host] if host else [],
        'storyteller': host['id'] if host else None,
        'statements': ['', '', ''],
        'lieIndex': None,
        'votes': {},
        'round': 0,
        'phase': 'lobby',
        'scores': {},
        'roundHistory': [],
        'chatHistory': []
    }
    
    if host:
        emit('updateRoom', rooms[room_code], to=room_code)
        emit('newMessage', {
            'type': 'system',
            'message': "New game created! Invite your friends!",
            'timestamp': datetime.now().isoformat()
        }, to=room_code)

if __name__ == '__main__':
    socketio.run(app, debug=False, host='0.0.0.0', port=5000)
else:
    application = app