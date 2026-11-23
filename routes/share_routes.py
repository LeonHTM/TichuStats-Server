from flask import Blueprint, request, jsonify,render_template
from logic.gameLogic import Game, recalculate, EloHistory, finish_game
from logic.shareLogic import get_valid_link

share_bp = Blueprint("share", __name__)

#Under constructniion
"""
@share_bp.route("/game/<int:id>/share/",methods=["POST"])
def

@share_bp.route("game/share/<int:token>", methods=["GET"])
def share_game(token):
    link = get_valid_link(token)
    if link is None:
        abort(404)
    return render_template("share-game.html", g=build_game_dict(link.game), link=link)
   




"""